#!/usr/bin/env bash
# Shebang: ejecuta el script con el bash que aparezca primero en el PATH.

# Modo estricto de bash:
#   -e          sale en cuanto un comando falla (código distinto de 0).
#   -u          trata como error usar una variable que no está definida.
#   -o pipefail en una tubería (a | b), falla si falla cualquiera de sus comandos,
#               no solo el último.
set -euo pipefail

# Carpeta absoluta donde vive este script (la raíz de tus dotfiles).
# ${BASH_SOURCE[0]} es la ruta del script; dirname se queda con su carpeta;
# cd + pwd la convierte en absoluta. Así funciona desde cualquier directorio.
DOTFILES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Origen: los skills versionados dentro del repositorio de dotfiles.
SOURCE_SKILLS="$DOTFILES_DIR/claude/skills"
# Destino: la carpeta donde Claude Code busca los skills personales.
TARGET_SKILLS="$HOME/.claude/skills"

# Crea la carpeta de destino si no existe. -p evita error si ya existe
# y crea también las carpetas intermedias (~/.claude).
mkdir -p "$TARGET_SKILLS"

# Recorre cada elemento dentro de claude/skills/.
for skill_path in "$SOURCE_SKILLS"/*; do
  # Si no es un directorio (un archivo suelto, o el patrón sin coincidencias), se salta.
  [ -d "$skill_path" ] || continue
  # Nombre de la carpeta del skill, por ejemplo "safe-migration-review".
  skill_name="$(basename "$skill_path")"
  # Crea (o reemplaza) el enlace simbólico ~/.claude/skills/<skill> -> dotfiles.
  #   -s  enlace simbólico.
  #   -f  reemplaza el enlace si ya existe (por eso el script es idempotente).
  #   -n  si el destino ya es un enlace a una carpeta, lo sustituye en lugar de
  #       crear otro enlace dentro de esa carpeta.
  ln -sfn "$skill_path" "$TARGET_SKILLS/$skill_name"
  # Mensaje informativo con el enlace creado.
  echo "Enlazado skill: $skill_name -> $TARGET_SKILLS/$skill_name"
done

# Da permiso de ejecución al validador para poder lanzarlo directamente.
# Como el skill está enlazado, el cambio se aplica al archivo real en dotfiles.
chmod +x "$SOURCE_SKILLS/safe-migration-review/scripts/check_migrations.py"
echo "Instalación completada."
