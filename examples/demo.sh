#!/usr/bin/env bash
# Prueba de punta a punta: crea un proyecto de ejemplo con una migración riesgosa
# y ejecuta el validador sobre él. Requiere haber corrido antes install.sh.

# Modo estricto (ver install.sh). Sin -e, porque el validador puede devolver 1
# a propósito cuando encuentra un hallazgo Crítico y no queremos cortar la prueba.
set -uo pipefail

# Carpeta temporal del proyecto de prueba. Se puede cambiar con DEMO_DIR=/otra/ruta.
DEMO_DIR="${DEMO_DIR:-/tmp/demo-app}"
# Ruta del validador ya instalado como skill de Claude Code.
CHECKER="$HOME/.claude/skills/safe-migration-review/scripts/check_migrations.py"

# Crea la carpeta de migraciones (y la del proyecto) si no existen.
mkdir -p "$DEMO_DIR/migrations"
# Entra en el proyecto; si falla, se detiene en vez de escribir en otro sitio.
cd "$DEMO_DIR" || exit 1
# Inicializa un repositorio git (el skill usa git status / git diff). -q = sin mensajes.
git init -q

# Primera migración: crea la tabla. Es segura y no debería dar hallazgos.
# El heredoc con 'EOF' entre comillas escribe el texto tal cual, sin expandir variables.
cat << 'EOF' > migrations/0001_init.sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    legacy_token TEXT
);
EOF

# Segunda migración: tres operaciones riesgosas, una por línea
# (borrar columna, índice sin CONCURRENTLY y DELETE sin WHERE).
cat << 'EOF' > migrations/0002_cleanup_and_index.sql
ALTER TABLE users DROP COLUMN legacy_token;
CREATE INDEX idx_users_email ON users(email);
DELETE FROM users;
EOF

# Ejecuta el validador sobre toda la carpeta de migraciones.
python3 "$CHECKER" migrations/
# $? guarda el código de salida del último comando: 1 si hubo algún Crítico, 0 si no.
echo "Código de salida: $?"
