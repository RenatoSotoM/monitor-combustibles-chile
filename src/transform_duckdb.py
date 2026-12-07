"""Ejecuta el pipeline analítico en DuckDB y exporta las tablas Gold."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import duckdb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
SQL_FILES = [
    ROOT_DIR / "sql" / "01_modelo_estrella.sql",
    ROOT_DIR / "sql" / "02_metricas_negocio.sql",
]
GOLD_DIR = ROOT_DIR / "data" / "gold"

PARQUET_EXPORTS = [
    "dim_estacion",
    "fact_precios",
    "vw_data_quality",
    "vw_poder_adquisitivo",
    "vw_brecha_autoservicio",
    "vw_cohete_y_pluma",
]

CSV_EXPORTS = [
    "vw_poder_adquisitivo",
    "vw_data_quality",
]


def main() -> int:
    """Ejecuta los scripts SQL en DuckDB y exporta los resultados a data/gold/."""
    GOLD_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(database=":memory:")
    try:
        for sql_path in SQL_FILES:
            logger.info("Ejecutando %s", sql_path.relative_to(ROOT_DIR))
            sql_text = sql_path.read_text(encoding="utf-8")
            con.execute(sql_text)

        for name in PARQUET_EXPORTS:
            parquet_path = (GOLD_DIR / f"{name}.parquet").as_posix()
            con.execute(
                f"COPY (SELECT * FROM {name}) TO '{parquet_path}' (FORMAT PARQUET, COMPRESSION SNAPPY)"
            )
            count = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            logger.info("Exportado %s -> %s (%d filas)", name, parquet_path, count)

        for name in CSV_EXPORTS:
            csv_path = (GOLD_DIR / f"{name}.csv").as_posix()
            con.execute(
                f"COPY (SELECT * FROM {name}) TO '{csv_path}' (HEADER, DELIMITER ',')"
            )
            logger.info("Exportado CSV %s -> %s", name, csv_path)

        return 0
    except Exception as exc:
        logger.exception("Error en transformación DuckDB: %s", exc)
        return 1
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
