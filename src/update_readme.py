"""Actualiza el bloque de KPIs en README.md a partir de las tablas en data/gold/."""

from __future__ import annotations

import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
GOLD_DIR = ROOT_DIR / "data" / "gold"
README_PATH = ROOT_DIR / "README.md"
CHILE_TZ = ZoneInfo("America/Santiago")

KPI_START = "<!-- KPI_START -->"
KPI_END = "<!-- KPI_END -->"


def build_kpi_block(con: duckdb.DuckDBPyConnection) -> str:
    """Construye el bloque Markdown con KPIs de calidad y resumen nacional."""
    dim_estacion = (GOLD_DIR / "dim_estacion.parquet").as_posix()
    vw_dq = (GOLD_DIR / "vw_data_quality.parquet").as_posix()
    vw_pa = (GOLD_DIR / "vw_poder_adquisitivo.parquet").as_posix()

    total_estaciones = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{dim_estacion}')"
    ).fetchone()[0]

    dq_summary = con.execute(
        f"""
        SELECT
            COUNT(*) AS total_registros,
            SUM(CASE WHEN NOT es_anomalia THEN 1 ELSE 0 END) AS registros_validos,
            SUM(CASE WHEN es_anomalia THEN 1 ELSE 0 END) AS total_anomalias
        FROM read_parquet('{vw_dq}')
        """
    ).fetchone()
    total_registros, registros_validos, total_anomalias = dq_summary

    anomalias_detalle = con.execute(
        f"""
        SELECT
            motivo_anomalia,
            COUNT(*) AS cantidad
        FROM read_parquet('{vw_dq}')
        WHERE es_anomalia
        GROUP BY motivo_anomalia
        ORDER BY cantidad DESC
        """
    ).fetchall()

    resumen_nacional = con.execute(
        f"""
        SELECT
            combustible_base,
            COUNT(*) AS registros,
            ROUND(AVG(precio), 0) AS precio_prom,
            ROUND(MIN(precio), 0) AS precio_min,
            ROUND(MAX(precio), 0) AS precio_max,
            ROUND(AVG(litros_por_25000), 2) AS litros_25000_prom
        FROM read_parquet('{vw_pa}')
        WHERE combustible_base IN ('Gasolina 93', 'Gasolina 95', 'Gasolina 97', 'Diésel')
        GROUP BY combustible_base
        ORDER BY CASE combustible_base
            WHEN 'Gasolina 93' THEN 1
            WHEN 'Gasolina 95' THEN 2
            WHEN 'Gasolina 97' THEN 3
            WHEN 'Diésel' THEN 4
        END
        """
    ).fetchall()

    ahora_cl = datetime.now(CHILE_TZ).strftime("%Y-%m-%d %H:%M %Z")

    lines = [
        KPI_START,
        f"**Última actualización:** `{ahora_cl}`",
        "",
        "### Salud del Pipeline (Data Quality)",
        f"- **Estaciones activas:** {total_estaciones:,}".replace(",", "."),
        f"- **Registros evaluados:** {total_registros:,} ({registros_validos:,} válidos / {total_anomalias:,} anomalías filtradas)".replace(",", "."),
    ]

    if anomalias_detalle:
        desglose = ", ".join(f"`{motivo}`: {cant}" for motivo, cant in anomalias_detalle)
        lines.append(f"- **Desglose de anomalías:** {desglose}")

    lines.extend(
        [
            "",
            "### Resumen Nacional (último snapshot válido)",
            "| Combustible | Registros válidos | Precio Promedio (CLP/L) | Mínimo (CLP/L) | Máximo (CLP/L) | Litros por $25.000 CLP (prom.) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )

    for comb, regs, p_prom, p_min, p_max, litros in resumen_nacional:
        lines.append(
            f"| {comb} | {regs:,} | ${int(p_prom):,} | ${int(p_min):,} | ${int(p_max):,} | {litros:.2f} L |".replace(",", ".")
        )

    lines.append(KPI_END)
    return "\n".join(lines)


def update_readme_content(readme_text: str, kpi_block: str) -> str:
    """Reemplaza el bloque delimitado por KPI_START y KPI_END en README.md."""
    pattern = re.compile(
        rf"{re.escape(KPI_START)}.*?{re.escape(KPI_END)}",
        flags=re.DOTALL,
    )
    if not pattern.search(readme_text):
        raise ValueError(f"No se encontraron los marcadores {KPI_START} / {KPI_END} en README.md")
    return pattern.sub(kpi_block, readme_text, count=1)


def main() -> int:
    """Lee la capa Gold y actualiza el bloque KPI en README.md."""
    if not README_PATH.exists():
        logger.error("No existe %s", README_PATH)
        return 1

    con = duckdb.connect(database=":memory:")
    try:
        kpi_block = build_kpi_block(con)
        current_text = README_PATH.read_text(encoding="utf-8")
        updated_text = update_readme_content(current_text, kpi_block)
        README_PATH.write_text(updated_text, encoding="utf-8")
        logger.info("README.md actualizado correctamente con KPIs desde data/gold/")
        return 0
    except Exception as exc:
        logger.exception("Error al actualizar README.md: %s", exc)
        return 1
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
