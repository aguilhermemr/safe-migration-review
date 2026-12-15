#!/usr/bin/env python3
# Shebang: permite ejecutar el archivo directamente (./check_migrations.py)
# usando el primer "python3" que aparezca en el PATH del sistema.
"""Analizador estático rápido para archivos de migración de base de datos."""

# Hace que las anotaciones de tipo se guarden como texto y no se evalúen al
# cargar el módulo. Así funcionan sintaxis como "int | None" o "list[Path]"
# también en versiones de Python algo más antiguas (3.7+).
from __future__ import annotations

import argparse  # Lee los argumentos de la línea de comandos (rutas y --json).
import json  # Genera la salida en formato JSON cuando se pide --json.
import re  # Expresiones regulares para reconocer las sentencias SQL peligrosas.
import sys  # Da acceso a sys.exit() para devolver el código de salida.
from dataclasses import asdict, dataclass  # Clase de datos para cada hallazgo y su conversión a dict.
from pathlib import Path  # Manejo de rutas de archivos de forma portable.
from typing import Iterable  # Tipo genérico: cualquier cosa que se pueda recorrer con un for.

# Extensiones de archivo que se consideran migraciones. Cubre SQL puro y
# migraciones escritas en Python (Alembic, Django) o JS/TS (Knex, Prisma, etc.).
SUPPORTED_EXTENSIONS = {".sql", ".py", ".ts", ".js"}

# Lista de reglas. Cada regla es una tupla (severidad, identificador, patrón).
# Los patrones se compilan una sola vez aquí para no recompilarlos en cada línea.
# re.IGNORECASE hace que "drop table" y "DROP TABLE" coincidan por igual.
DESTRUCTIVE_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "Crítico",
        "DROP_TABLE",
        # \b marca un límite de palabra y \s+ uno o más espacios:
        # detecta "DROP TABLE" pero no palabras que solo lo contengan.
        re.compile(r"\bDROP\s+TABLE\b", re.IGNORECASE),
    ),
    (
        "Crítico",
        "TRUNCATE_TABLE",
        # "TRUNCATE" seguido opcionalmente de "TABLE" y después un nombre
        # (\S+ = uno o más caracteres que no son espacio).
        re.compile(r"\bTRUNCATE\s+(?:TABLE\s+)?\S+", re.IGNORECASE),
    ),
    (
        "Alto",
        "DROP_COLUMN",
        # Dos variantes unidas con "|": "DROP COLUMN" directo, o
        # "ALTER COLUMN <nombre> DROP ..." (por ejemplo, DROP DEFAULT o DROP NOT NULL).
        re.compile(r"\bDROP\s+COLUMN\b|\bALTER\s+COLUMN\s+\S+\s+DROP\b", re.IGNORECASE),
    ),
    (
        "Alto",
        "UNSAFE_DELETE",
        # Línea que empieza por "DELETE FROM <tabla>" y en la que, hasta el final
        # de la línea ($), no aparece la palabra WHERE. (?!\bWHERE\b) es una
        # "anticipación negativa": cada carácter consumido por "." se acepta solo
        # si en esa posición no empieza un WHERE. Limitación: si el WHERE está en
        # la línea siguiente, la regla también salta (falso positivo aceptable).
        re.compile(r"^\s*DELETE\s+FROM\s+\S+(?:(?!\bWHERE\b).)*$", re.IGNORECASE | re.MULTILINE),
    ),
    (
        "Medio",
        "COLUMN_TYPE_CHANGE",
        # Cambio de tipo de una columna: "ALTER COLUMN ... TYPE" o
        # "ALTER <tabla> ALTER COLUMN ... TYPE". En PostgreSQL suele reescribir la tabla.
        re.compile(r"\bALTER\s+(?:COLUMN\b.*\bTYPE\b|\S+\s+ALTER\s+COLUMN\b.*\bTYPE\b)", re.IGNORECASE),
    ),
    (
        "Medio",
        "SET_NOT_NULL",
        # Añadir NOT NULL obliga a revisar todas las filas existentes y falla si hay NULLs.
        re.compile(r"\bSET\s+NOT\s+NULL\b", re.IGNORECASE),
    ),
    (
        "Medio",
        "NON_CONCURRENT_INDEX",
        # "CREATE [UNIQUE] INDEX" cuya siguiente palabra NO es CONCURRENTLY.
        # (?!CONCURRENTLY\b) descarta la versión no bloqueante de PostgreSQL.
        re.compile(r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY\b)\S+", re.IGNORECASE),
    ),
]

# Prefijo numérico al inicio del nombre del archivo, seguido de "_" o "-"
# (por ejemplo "0002_" en "0002_cleanup.sql"). El grupo (\d+) captura el número.
PREFIX_PATTERN = re.compile(r"^(\d+)[_-]")


# @dataclass genera automáticamente el constructor y la representación de la clase.
# Cada instancia es un hallazgo del análisis.
@dataclass
class Finding:
    severity: str  # "Crítico", "Alto", "Medio" o "Bajo".
    rule: str  # Identificador de la regla que saltó (por ejemplo "DROP_TABLE").
    file: str  # Ruta absoluta del archivo afectado.
    line: int | None  # Número de línea, o None si el hallazgo es de todo el archivo.
    message: str  # Descripción legible del problema.


def iter_migration_files(targets: Iterable[Path]) -> list[Path]:
    """Convierte las rutas recibidas (archivos o carpetas) en una lista de archivos únicos."""
    files: list[Path] = []  # Resultado final, en orden de descubrimiento.
    seen: set[Path] = set()  # Rutas ya añadidas, para no repetir un archivo.

    for target in targets:
        # Las rutas que no existen se ignoran en silencio.
        if not target.exists():
            continue
        if target.is_file():
            # resolve() convierte la ruta en absoluta y resuelve enlaces simbólicos,
            # así el mismo archivo pasado de dos formas distintas se cuenta una vez.
            resolved = target.resolve()
            # Solo se aceptan extensiones soportadas (en minúsculas para que .SQL también valga).
            if resolved.suffix.lower() in SUPPORTED_EXTENSIONS and resolved not in seen:
                seen.add(resolved)
                files.append(resolved)
        elif target.is_dir():
            # rglob("*") recorre la carpeta de forma recursiva (subcarpetas incluidas).
            # sorted() da un orden estable, útil para que la salida sea reproducible.
            for candidate in sorted(target.rglob("*")):
                if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_EXTENSIONS:
                    resolved = candidate.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        files.append(resolved)

    return files


def detect_sequence_conflicts(files: list[Path]) -> list[Finding]:
    """Detecta archivos que comparten el mismo prefijo numérico (por ejemplo dos "0003_...")."""
    findings: list[Finding] = []
    # Diccionario: prefijo numérico -> lista de archivos con ese prefijo.
    by_prefix: dict[str, list[Path]] = {}

    for path in files:
        # path.stem es el nombre sin extensión ("0002_cleanup" para "0002_cleanup.sql").
        match = PREFIX_PATTERN.match(path.stem)
        if match:
            # Se quitan los ceros a la izquierda para que "002" y "2" cuenten igual.
            # Si el prefijo era solo ceros ("000"), queda "" y se usa "0".
            prefix = match.group(1).lstrip("0") or "0"
            # setdefault crea la lista vacía la primera vez y luego añade el archivo.
            by_prefix.setdefault(prefix, []).append(path)

    # Se recorren los prefijos en orden numérico (int) y no alfabético ("10" va después de "9").
    for prefix, grouped in sorted(by_prefix.items(), key=lambda item: int(item[0])):
        # Más de un archivo con el mismo prefijo = conflicto de orden de migraciones.
        if len(grouped) > 1:
            names = ", ".join(str(p) for p in grouped)
            findings.append(
                Finding(
                    severity="Alto",
                    rule="DUPLICATE_SEQUENCE_PREFIX",
                    file=str(grouped[-1]),  # Se señala el último archivo del grupo.
                    line=None,  # El problema es del archivo entero, no de una línea.
                    message=f"Prefijo numérico duplicado '{prefix}' detectado entre: {names}",
                )
            )

    return findings


def scan_file(path: Path) -> list[Finding]:
    """Aplica todas las reglas de DESTRUCTIVE_RULES a cada línea de un archivo."""
    findings: list[Finding] = []
    # Lee el archivo como UTF-8. errors="replace" sustituye los bytes no válidos
    # por un carácter de reemplazo en vez de detener el análisis con un error.
    content = path.read_text(encoding="utf-8", errors="replace")

    # Un archivo vacío (o solo con espacios y saltos de línea) suele ser un descuido.
    if not content.strip():
        findings.append(
            Finding(
                severity="Bajo",
                rule="EMPTY_MIGRATION",
                file=str(path),
                line=1,
                message="El archivo de migración está vacío o solo contiene espacios.",
            )
        )
        # No tiene sentido seguir analizando un archivo vacío.
        return findings

    # splitlines() separa el contenido en líneas sin el salto de línea final.
    lines = content.splitlines()
    # enumerate(..., start=1) numera las líneas desde 1, como en un editor.
    for line_idx, line in enumerate(lines, start=1):
        stripped = line.strip()  # Línea sin espacios al principio ni al final.
        # Se saltan las líneas vacías y las que empiezan por un comentario
        # (SQL "--", Python "#", JS/TS "//" y bloques "/*").
        # Nota: un comentario que sigue a código en la misma línea sí se analiza.
        if not stripped or stripped.startswith(("--", "#", "//", "/*")):
            continue

        # Se prueban todas las reglas sobre la misma línea: una línea puede
        # generar varios hallazgos si coincide con más de una regla.
        for severity, rule, pattern in DESTRUCTIVE_RULES:
            # search() busca la coincidencia en cualquier parte de la línea.
            if pattern.search(line):
                findings.append(
                    Finding(
                        severity=severity,
                        rule=rule,
                        file=str(path),
                        line=line_idx,
                        # Se muestran como máximo 120 caracteres para no saturar la salida.
                        message=f"Coincidencia con regla {rule}: {stripped[:120]}",
                    )
                )

    return findings


def main() -> int:
    """Punto de entrada: lee argumentos, analiza y devuelve el código de salida."""
    # Configura el analizador de argumentos con una descripción para --help.
    parser = argparse.ArgumentParser(
        description="Detecta operaciones destructivas o conflictos en archivos de migración."
    )
    # Argumento posicional obligatorio: una o más rutas (nargs="+").
    parser.add_argument(
        "paths",
        nargs="+",
        help="Archivos o directorios de migración a revisar.",
    )
    # Bandera opcional: si aparece, args.json vale True.
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emite el resultado en formato JSON.",
    )
    args = parser.parse_args()

    # Convierte cada texto recibido en un objeto Path y obtiene la lista de archivos.
    target_paths = [Path(p) for p in args.paths]
    files = iter_migration_files(target_paths)

    # Si no hay ningún archivo compatible, se informa y se sale con éxito (código 0).
    if not files:
        if args.json:
            print(json.dumps({"files_scanned": 0, "findings": []}, indent=2))
        else:
            print("No se encontraron archivos de migración compatibles (.sql, .py, .ts, .js).")
        return 0

    # Primero los conflictos de numeración entre archivos...
    findings: list[Finding] = detect_sequence_conflicts(files)
    # ...y después los hallazgos línea a línea de cada archivo.
    for file_path in files:
        findings.extend(scan_file(file_path))

    if args.json:
        # Salida para máquinas (la usa Claude Code): asdict() convierte cada Finding en dict.
        payload = {
            "files_scanned": len(files),
            "findings": [asdict(f) for f in findings],
        }
        # ensure_ascii=False conserva tildes y eñes en lugar de escaparlas (í).
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        # Salida para personas: un resumen y una línea por hallazgo.
        print(f"Archivos analizados: {len(files)} | Hallazgos: {len(findings)}")
        for item in findings:
            # Formato "archivo:línea", o solo el archivo si el hallazgo no tiene línea.
            loc = f"{item.file}:{item.line}" if item.line is not None else item.file
            print(f"[{item.severity}] ({item.rule}) {loc} -> {item.message}")

    # Código de salida 1 si hay al menos un hallazgo Crítico, 0 en otro caso.
    # Esto permite usar el script en CI o en hooks de git para bloquear el merge.
    has_critical = any(f.severity == "Crítico" for f in findings)
    return 1 if has_critical else 0


# Este bloque solo se ejecuta cuando el archivo se lanza como script,
# no cuando se importa desde otro módulo. sys.exit() pasa el código de salida al sistema.
if __name__ == "__main__":
    sys.exit(main())
