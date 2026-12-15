# Checklist de Riesgos en Migraciones (PostgreSQL & Despliegues Sin Downtime)

## Patrones peligrosos vs. Alternativas seguras

| Operación peligrosa | Riesgo principal | Estrategia segura (Expand / Contract) |
| :--- | :--- | :--- |
| `DROP COLUMN` directo | Errores en instancias de la app que aún consultan la columna. | 1. Dejar de usar la columna en código.<br>2. Desplegar código.<br>3. Eliminar la columna en una migración posterior. |
| `RENAME COLUMN` / `RENAME TABLE` | Ruptura inmediata en despliegues graduales (*rolling deploy*). | Crear columna nueva, sincronizar escrituras (*dual-write*), migrar datos históricos (*backfill*), cambiar lecturas y borrar la antigua. |
| `ADD COLUMN ... NOT NULL` sin `DEFAULT` | Falla si la tabla tiene filas o bloquea la tabla mientras evalúa registros. | Añadir columna nullable -> hacer *backfill* por lotes -> añadir restricción `NOT NULL` (`NOT VALID` + `VALIDATE CONSTRAINT`). |
| `CREATE INDEX` sin `CONCURRENTLY` | Adquiere `SHARE` lock y bloquea escrituras (`INSERT/UPDATE/DELETE`) durante la construcción. | Usar `CREATE INDEX CONCURRENTLY` (fuera de bloque transaccional `BEGIN/COMMIT`). |
| `ALTER COLUMN ... TYPE` | Reescribe toda la tabla con `ACCESS EXCLUSIVE` lock. | Evaluar compatibilidad binaria o aplicar patrón *Expand / Contract* con columna nueva. |
