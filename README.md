# safe-migration-review

Skill para [Claude Code](https://claude.com/claude-code) que audita migraciones de base de datos (sobre todo PostgreSQL) **antes** de aplicarlas o hacer merge. Detecta operaciones que bloquean tablas, pierden datos o rompen despliegues sin downtime, y entrega un informe con veredicto, hallazgos por severidad y pasos de verificación.

El skill combina dos piezas:

1. **Un pre-filtro estático en Python** (`check_migrations.py`) que revisa cada línea de las migraciones con expresiones regulares y marca operaciones peligrosas. Es rápido, determinista y no necesita conexión a la base de datos.
2. **Instrucciones para Claude** (`SKILL.md` y `risk-checklist.md`) que le dicen cómo contrastar esos hallazgos con el contexto del proyecto (motor, ORM, historial de git) y cómo redactar el informe.

La documentación técnica en formato IEEE está en tres idiomas: [español](docs/documentacion-tecnica-ieee.pdf), [português](docs/documentacion-tecnica-ieee-pt.pdf) y [English](docs/documentacion-tecnica-ieee-en.pdf).

## Estructura del repositorio

```
safe-migration-review/
├── README.md                           # Este documento
├── docs/
│   ├── documentacion-tecnica-ieee.pdf      # Documentación técnica IEEE (español)
│   ├── documentacion-tecnica-ieee-pt.pdf   # Versión en portugués
│   └── documentacion-tecnica-ieee-en.pdf   # Versión en inglés
├── install.sh                          # Enlaza los skills en ~/.claude/skills (idempotente)
├── examples/
│   └── demo.sh                         # Prueba de punta a punta con una migración riesgosa
└── claude/
    └── skills/
        └── safe-migration-review/
            ├── SKILL.md                # Metadatos e instrucciones del skill
            ├── references/
            │   └── risk-checklist.md   # Patrones peligrosos y su alternativa segura
            └── scripts/
                └── check_migrations.py # Pre-filtro estático
```

La carpeta `claude/skills/` tiene la misma forma que dentro de un repositorio de dotfiles, así que puedes copiarla tal cual a los tuyos.

## Requisitos

- Claude Code instalado.
- Python 3.7 o superior (solo biblioteca estándar, sin dependencias).
- Bash y git (para `install.sh`, la prueba y el análisis de cambios).

## Instalación

```bash
git clone https://github.com/aguilhermemr/safe-migration-review.git
cd safe-migration-review
./install.sh
```

`install.sh` crea `~/.claude/skills` si no existe y enlaza ahí cada carpeta de `claude/skills/` con un enlace simbólico. Puedes ejecutarlo varias veces sin efectos secundarios: cada vez reemplaza el enlace anterior. Al estar enlazado, cualquier cambio que hagas en el repositorio se refleja al instante en Claude Code.

## Uso

### Dentro de Claude Code

El skill tiene `disable-model-invocation: true`, así que no se activa solo: lo invocas tú cuando quieres una revisión.

```
/safe-migration-review revisa la migración migrations/0002_cleanup_and_index.sql
```

Claude identifica los archivos cambiados con `git status` y `git diff`, ejecuta el validador con `--json`, consulta la checklist y responde con:

1. **Resumen ejecutivo** con un veredicto: `Apto`, `Apto con precauciones` o `Bloqueado / Alto riesgo`.
2. **Hallazgos por severidad** (`Crítico`, `Alto`, `Medio`, `Bajo`), cada uno con archivo, línea, riesgo y alternativa segura.
3. **Verificación recomendada** antes del merge o el despliegue.

El skill solo tiene permiso para leer, buscar y ejecutar comandos (`Bash, Read, Grep, Glob`), y sus instrucciones le prohíben aplicar migraciones o tocar datos sin tu confirmación.

### El validador por sí solo

También puedes usar el script directamente, por ejemplo en CI o en un hook de git:

```bash
python3 ~/.claude/skills/safe-migration-review/scripts/check_migrations.py migrations/
python3 ~/.claude/skills/safe-migration-review/scripts/check_migrations.py migrations/ --json
```

Acepta archivos o carpetas (las recorre de forma recursiva) con extensión `.sql`, `.py`, `.ts` o `.js`. Devuelve código de salida `1` si hay algún hallazgo `Crítico` y `0` en otro caso, así que puede bloquear un pipeline.

## Reglas del validador

| Regla | Severidad | Qué detecta |
| :--- | :--- | :--- |
| `DROP_TABLE` | Crítico | `DROP TABLE` |
| `TRUNCATE_TABLE` | Crítico | `TRUNCATE [TABLE] x` |
| `DROP_COLUMN` | Alto | `DROP COLUMN` o `ALTER COLUMN x DROP` |
| `UNSAFE_DELETE` | Alto | `DELETE FROM` sin `WHERE` en la misma línea |
| `DUPLICATE_SEQUENCE_PREFIX` | Alto | Dos archivos con el mismo prefijo numérico |
| `COLUMN_TYPE_CHANGE` | Medio | `ALTER COLUMN ... TYPE` |
| `SET_NOT_NULL` | Medio | `SET NOT NULL` |
| `NON_CONCURRENT_INDEX` | Medio | `CREATE [UNIQUE] INDEX` sin `CONCURRENTLY` |
| `EMPTY_MIGRATION` | Bajo | Archivo vacío |

## Cómo funciona `check_migrations.py`

1. **Lee los argumentos** con `argparse`: una o más rutas y la bandera opcional `--json`.
2. **Reúne los archivos** (`iter_migration_files`): convierte cada ruta en absoluta, recorre carpetas con `rglob`, filtra por extensión y elimina duplicados.
3. **Busca conflictos de numeración** (`detect_sequence_conflicts`): agrupa los archivos por su prefijo numérico (`0002_...`), ignorando ceros a la izquierda, y avisa si dos comparten número.
4. **Analiza cada archivo** (`scan_file`): marca los vacíos, salta líneas vacías y comentarios (`--`, `#`, `//`, `/*`) y aplica todas las reglas a cada línea restante. Una línea puede generar varios hallazgos.
5. **Emite el resultado** en texto o en JSON y termina con código `1` si hay algún `Crítico`.

El código fuente está comentado línea a línea en español.

### Limitaciones conocidas

- Analiza **línea a línea**: una sentencia repartida en varias líneas puede escaparse o dar un falso positivo (por ejemplo, un `DELETE FROM` con el `WHERE` en la línea siguiente se marca como inseguro).
- No ejecuta SQL ni conoce el tamaño de las tablas: un `CREATE INDEX` en una tabla vacía también se marca. Por eso Claude contrasta cada hallazgo con el contexto antes de dar el veredicto.
- Los comentarios al final de una línea con código sí se analizan.

## Prueba rápida

Con el skill instalado:

```bash
./examples/demo.sh
```

Crea `/tmp/demo-app` con dos migraciones y ejecuta el validador. Salida esperada:

```
Archivos analizados: 2 | Hallazgos: 3
[Alto] (DROP_COLUMN) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:1 -> Coincidencia con regla DROP_COLUMN: ALTER TABLE users DROP COLUMN legacy_token;
[Medio] (NON_CONCURRENT_INDEX) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:2 -> Coincidencia con regla NON_CONCURRENT_INDEX: CREATE INDEX idx_users_email ON users(email);
[Alto] (UNSAFE_DELETE) /tmp/demo-app/migrations/0002_cleanup_and_index.sql:3 -> Coincidencia con regla UNSAFE_DELETE: DELETE FROM users;
Código de salida: 0
```

El código de salida es `0` porque ninguno de los hallazgos es `Crítico`. Después puedes abrir Claude Code en `/tmp/demo-app` y lanzar `/safe-migration-review` para ver el informe completo.
