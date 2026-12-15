# safe-migration-review: revisão segura de migrações com Claude Code

15 de dezembro de 2026 · Angel Guillermo Morales Romero

> Versão em PDF: [explicacao-pt.pdf](explicacao-pt.pdf)

## Resumo

O safe-migration-review é um skill para o Claude Code que audita migrações de banco de dados, sobretudo de PostgreSQL, antes que sejam aplicadas ou entrem no merge. Ele combina um validador estático em Python, que marca operações perigosas linha a linha, com instruções que orientam o Claude a interpretar esses achados no contexto do projeto.

O resultado é um relatório com três partes: um veredito (`Apto`, `Apto con precauciones` ou `Bloqueado / Alto riesgo`), os achados por severidade com a alternativa segura de cada um e os comandos de verificação recomendados antes do deploy. O código está em [github.com/aguilhermemr/safe-migration-review](https://github.com/aguilhermemr/safe-migration-review), comentado linha a linha em espanhol.

Os rótulos do relatório e as mensagens do validador saem em espanhol, porque o skill foi escrito nesse idioma.

## O problema

Uma migração que parece inofensiva no diff pode derrubar a produção. Em PostgreSQL, várias operações comuns travam tabelas inteiras ou apagam dados de forma irreversível, e o risco só aparece quando a tabela é grande ou quando o deploy é gradual.

- **Bloqueios:** `CREATE INDEX` sem `CONCURRENTLY` adquire um lock `SHARE` e bloqueia escritas durante toda a construção do índice; `ALTER COLUMN ... TYPE` reescreve a tabela com `ACCESS EXCLUSIVE`.
- **Perda de dados:** `DROP TABLE`, `TRUNCATE`, `DROP COLUMN` e `DELETE` sem `WHERE` não têm volta sem backup.
- **Deploys sem downtime:** renomear ou remover uma coluna num único passo quebra as instâncias da aplicação antiga que ainda estão rodando durante um rolling deploy.
- **Ordem das migrações:** dois arquivos com o mesmo prefixo numérico (`0003_...`) deixam a ordem de execução ambígua.

Revisar isso à mão em cada pull request é lento e depende de quem revisa lembrar de cada regra. O skill torna essa revisão sistemática e repetível.

## Como funciona

O skill junta três peças: o `SKILL.md`, que diz ao Claude o que fazer; o script `check_migrations.py`, que faz uma triagem automática; e o `risk-checklist.md`, que o Claude consulta para interpretar o que o script encontrou.

```mermaid
flowchart TD
    A["1. Você chama /safe-migration-review<br/><small>Só roda quando você digita o comando</small>"] --> B["2. O Claude lê o SKILL.md<br/><small>Roteiro da revisão; ferramentas: Bash, Read, Grep e Glob</small>"]
    B --> C["3. Encontra o que mudou<br/><small>git status e git diff</small>"]
    C --> D["4. Roda check_migrations.py --json<br/><small>Pré-filtro por regex: arquivo, linha e severidade</small>"]
    D --> E["5. Contrasta com o risk-checklist.md<br/><small>Achados cruzados com o esquema e as queries do projeto</small>"]
    E --> F["6. Entrega o relatório<br/><small>Veredito, achados por severidade e verificação</small>"]
```

*O script faz o pré-filtro e o Claude decide o veredito.*

O script nunca decide sozinho: ele aponta linhas suspeitas, e o Claude decide se o risco é real olhando o contexto do projeto. Como o skill não tem acesso a Edit nem Write, a revisão não altera nenhum arquivo.

### O que o script faz por dentro

1. **Reúne os arquivos:** aceita arquivos ou pastas e fica só com extensões `.sql`, `.py`, `.ts` e `.js`, sem repetir nenhum.
2. **Procura prefixos duplicados:** dois arquivos com o mesmo número, como dois `0003_...`, geram um achado `Alto`.
3. **Lê cada arquivo linha a linha:** um arquivo vazio vira um achado `Bajo`; linhas em branco ou que começam com comentário são puladas.
4. **Aplica as regras:** cada linha é comparada com as expressões regulares da tabela de regras, e cada coincidência vira um achado com severidade, regra, arquivo e linha.
5. **Mostra o resultado:** em texto ou em JSON com `--json`. O código de saída é 1 quando existe algum achado `Crítico` e 0 nos outros casos, o que permite usar o script em CI.

## Regras detectadas

O validador aplica nove regras. Basta um achado Crítico para o script terminar com código de saída 1, o que permite usá-lo para bloquear um pipeline de CI ou um hook de git.

| Regra | Severidade | O que detecta | Por que importa |
| --- | --- | --- | --- |
| `DROP_TABLE` | Crítico | `DROP TABLE` | Apaga a tabela e todos os dados |
| `TRUNCATE_TABLE` | Crítico | `TRUNCATE [TABLE] x` | Esvazia a tabela de uma vez |
| `DROP_COLUMN` | Alto | `DROP COLUMN` ou `ALTER COLUMN x DROP` | Quebra a versão da aplicação que ainda lê a coluna |
| `UNSAFE_DELETE` | Alto | `DELETE FROM` sem `WHERE` na mesma linha | Remove todas as linhas |
| `DUPLICATE_SEQUENCE_PREFIX` | Alto | Dois arquivos com o mesmo prefixo numérico | Ordem de execução ambígua |
| `COLUMN_TYPE_CHANGE` | Médio | `ALTER COLUMN ... TYPE` | Pode reescrever a tabela com lock exclusivo |
| `SET_NOT_NULL` | Médio | `SET NOT NULL` | Varre a tabela e falha se houver valores nulos |
| `NON_CONCURRENT_INDEX` | Médio | `CREATE [UNIQUE] INDEX` sem `CONCURRENTLY` | Bloqueia escritas durante a criação do índice |
| `EMPTY_MIGRATION` | Baixo | Arquivo vazio | Geralmente um esquecimento |

Os nomes das severidades no relatório ficam em espanhol: `Crítico`, `Alto`, `Medio` e `Bajo`.

## Instalação

A instalação cria um link simbólico do skill em `~/.claude/skills`, a pasta onde o Claude Code procura skills pessoais. Requisitos: Claude Code, Python 3.7 ou superior (só biblioteca padrão), Bash e git.

```bash
git clone https://github.com/aguilhermemr/safe-migration-review.git
cd safe-migration-review
./install.sh
```

O `install.sh` é idempotente: pode ser executado várias vezes, porque substitui o link anterior em vez de duplicá-lo. Como o skill fica ligado ao repositório, qualquer alteração nos arquivos aparece na hora no Claude Code.

Estrutura do repositório:

```
safe-migration-review/
├── README.md
├── install.sh                          # Liga os skills em ~/.claude/skills
├── examples/
│   └── demo.sh                         # Teste de ponta a ponta
└── claude/skills/safe-migration-review/
    ├── SKILL.md                        # Metadados e instruções do skill
    ├── references/risk-checklist.md    # Padrões perigosos e alternativa segura
    └── scripts/check_migrations.py     # Validador estático
```

## Exemplo de uso

Na demonstração, uma migração de três linhas gera três achados e nenhum Crítico. O script `examples/demo.sh` cria um projeto em `/tmp/demo-app` com duas migrações: a primeira cria a tabela `users`, e a segunda faz três operações arriscadas.

```sql
-- migrations/0002_cleanup_and_index.sql
ALTER TABLE users DROP COLUMN legacy_token;
CREATE INDEX idx_users_email ON users(email);
DELETE FROM users;
```

Saída real do validador, executado em 15 de dezembro de 2026:

```
Archivos analizados: 2 | Hallazgos: 3
[Alto] (DROP_COLUMN) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:1 -> Coincidencia con regla DROP_COLUMN: ALTER TABLE users DROP COLUMN legacy_token;
[Medio] (NON_CONCURRENT_INDEX) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:2 -> Coincidencia con regla NON_CONCURRENT_INDEX: CREATE INDEX idx_users_email ON users(email);
[Alto] (UNSAFE_DELETE) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:3 -> Coincidencia con regla UNSAFE_DELETE: DELETE FROM users;
Código de salida: 0
```

O código de saída é 0 porque nenhum achado é Crítico. Com `--json`, a mesma informação sai em formato estruturado, que é o que o Claude lê.

No Claude Code, a revisão completa é pedida com um comando:

```
/safe-migration-review revisa la migración migrations/0002_cleanup_and_index.sql
```

O Claude roda o validador, consulta a checklist e responde com o veredito, os riscos de bloqueio e de perda de dados e os passos de verificação. Para essa migração, o veredito esperado é `Bloqueado / Alto riesgo`, pelo `DELETE` sem filtro e pela remoção de coluna num único passo.

## Limitações

O validador é um pré-filtro rápido, não um parser de SQL, e por isso o veredito final fica com o Claude, que contrasta cada achado com o contexto.

- **Análise linha a linha:** uma instrução quebrada em várias linhas pode escapar ou gerar falso positivo. Um `DELETE FROM` com o `WHERE` na linha seguinte é marcado como inseguro.
- **Sem conexão com o banco:** o script não conhece o tamanho das tabelas, então um `CREATE INDEX` numa tabela vazia também é marcado.
- **Comentários no fim da linha:** linhas que começam com comentário são ignoradas, mas um comentário depois de código na mesma linha é analisado junto.
- **`ALTER COLUMN x DROP`:** a regra `DROP_COLUMN` também dispara com `DROP DEFAULT` e `DROP NOT NULL`, que não apagam a coluna.
- **Foco em PostgreSQL:** as regras e a checklist seguem o comportamento de locks do PostgreSQL; em MySQL ou SQLite alguns riscos mudam.

## Próximos passos

O repositório já tem o código, a instalação e a demo funcionando. O primeiro passo é torná-lo público no GitHub, para que o card do portfólio leve a uma página visível.

Depois disso, algumas melhorias possíveis, sem compromisso de prazo:

- Analisar instruções completas em vez de linhas, para reduzir os falsos positivos com SQL em várias linhas.
- Ajustar a regra `DROP_COLUMN` para não disparar com `DROP DEFAULT` e `DROP NOT NULL`.
- Adicionar regras para MySQL.
- Rodar o validador em CI ou num hook de pre-commit, usando o código de saída 1 para bloquear migrações críticas.
- Criar testes automatizados para cada regra.
