---
# Nombre del skill: también es el comando con el que se invoca (/safe-migration-review).
name: safe-migration-review
# Descripción que Claude lee para saber qué hace el skill y cuándo conviene usarlo.
description: Audita archivos de migración de base de datos, cambios de esquema y queries asociadas antes de aplicar o hacer merge, detectando bloqueos, pérdida de datos, falta de índices o rollback incompleto. Úsalo cuando el usuario pida revisar una migración, validar cambios de esquema SQL/ORM o preparar un despliegue de base de datos.
# Herramientas que Claude puede usar mientras el skill está activo: ejecutar comandos
# (para git y el script), leer archivos y buscar en el repositorio. No incluye Edit
# ni Write, así que la revisión no modifica archivos.
allowed-tools: Bash, Read, Grep, Glob
# true = Claude no lo activa por su cuenta; solo se ejecuta cuando tú escribes el comando.
disable-model-invocation: true
---

<!-- A partir de aquí empiezan las instrucciones que Claude sigue al invocar el skill.
     Los comentarios HTML como este no se ven al renderizar el Markdown, pero Claude sí los
     lee; puedes borrarlos si prefieres un prompt más corto. -->

# Revisión Segura de Migraciones de Base de Datos

<!-- Regla general de seguridad: revisar, nunca aplicar cambios por iniciativa propia. -->
Ejecuta esta revisión de forma metódica y objetiva antes de aprobar o ejecutar una migración. No apliques migraciones ni modifiques datos en entornos productivos sin confirmación explícita del usuario.

## 1. Alcance y contexto

<!-- Paso 1: averiguar qué archivos cambiaron. Paso 2: con qué motor y herramienta.
     Paso 3: pasar el pre-filtro automático y contrastarlo con la checklist. -->
1. Identifica los archivos modificados o añadidos relacionados con migraciones, modelos/esquemas o consultas mediante `git status` y `git diff` (o la ruta/rango indicado por el usuario).
2. Detecta el motor de base de datos y la herramienta o framework utilizado (por ejemplo, PostgreSQL/MySQL/SQLite, Alembic, Prisma, Drizzle, Flyway, Liquibase, Django o SQL directo).
3. Si existen archivos de migración modificados o añadidos, ejecuta `python3 ~/.claude/skills/safe-migration-review/scripts/check_migrations.py <rutas> --json` y consulta `references/risk-checklist.md` para contrastar los hallazgos automáticos con el contexto del esquema y las consultas del proyecto.
<!-- La ruta del script es absoluta porque Claude ejecuta el comando desde la carpeta de tu
     proyecto, no desde la del skill. --json devuelve un resultado fácil de interpretar. -->

## 2. Puntos críticos de auditoría

<!-- Las cinco categorías que Claude revisa además de lo que detecta el script. -->
Evalúa los cambios frente a estas categorías:

* **Compatibilidad hacia atrás (Zero-downtime / Rolling deploys):** Verifica si el código actual de producción seguirá funcionando mientras convive con el nuevo esquema durante un despliegue gradual (por ejemplo, evitar renombrar o borrar columnas en un solo paso si la app antigua aún las lee).
* **Bloqueos y rendimiento:** Detecta operaciones pesadas o bloqueantes en tablas grandes, creación de índices sin opción concurrente/no bloqueante cuando aplique, o cambios de tipo que reescriban toda la tabla.
* **Integridad y riesgo de pérdida de datos:** Revisa `DROP TABLE`, `DROP COLUMN`, truncados, cambios de tipo estrechos (`VARCHAR`, precisión numérica, `NOT NULL` sin *backfill* o valor por defecto) y restricciones de clave foránea o unicidad sobre datos existentes.
* **Reversibilidad y orden:** Comprueba si existe ruta de reversión/rollback coherente, si el orden de migraciones es consistente con el historial del repo y si se cubren casos límite (tablas vacías, valores `NULL`, duplicados).
* **Pruebas y verificación:** Identifica si hay pruebas de migración/integración o pasos de verificación local recomendados antes de pasar a staging o producción.

## 3. Formato de salida

<!-- Estructura fija del informe, para que todas las revisiones se lean igual. -->
Entrega el informe en este orden:

1. **Resumen ejecutivo:** Veredicto (`Apto`, `Apto con precauciones` o `Bloqueado / Alto riesgo`) y resumen en 2-4 líneas.
2. **Hallazgos por severidad (`Crítico`, `Alto`, `Medio`, `Bajo`):** Para cada hallazgo indica:
   * Archivo y línea (si aplica).
   * Riesgo concreto (qué puede fallar o degradarse).
   * Acción correctiva o alternativa segura recomendada.
3. **Verificación recomendada:** Comandos o comprobaciones puntuales que el desarrollador debería ejecutar antes del merge/despliegue.
