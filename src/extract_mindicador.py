"""Extracción de indicadores económicos (UTM y Dólar) desde mindicador.cl."""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

URL_MINDICADOR = "https://mindicador.cl/api"
INDICADORES_OBJETIVO = ("utm", "dolar")
CHILE_TZ = ZoneInfo("America/Santiago")
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


def build_session(retries: int = 3, backoff_factor: float = 1.0) -> requests.Session:
    """Crea una sesión HTTP con reintentos ante errores transitorios."""
    session = requests.Session()
    retry = Retry(
        total=retries,
        read=retries,
        connect=retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "monitor-combustibles-chile/1.0"})
    return session


def parse_indicators(payload: dict, fecha_extraccion: datetime) -> pd.DataFrame:
    """Extrae UTM y Dólar observado desde la respuesta de mindicador.cl."""
    rows: list[dict] = []
    for key in INDICADORES_OBJETIVO:
        ind = payload.get(key)
        if not isinstance(ind, dict) or ind.get("valor") is None:
            raise ValueError(f"Indicador '{key}' ausente o sin valor en mindicador.cl")
        rows.append(
            {
                "codigo": ind.get("codigo"),
                "nombre": ind.get("nombre"),
                "unidad_medida": ind.get("unidad_medida"),
                "fecha_indicador": ind.get("fecha"),
                "valor": ind.get("valor"),
                "fecha_extraccion": fecha_extraccion,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError("El DataFrame de mindicador.cl resultó vacío.")

    df["fecha_indicador"] = pd.to_datetime(df["fecha_indicador"], errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce").astype("float64")
    df["fecha_extraccion"] = pd.to_datetime(df["fecha_extraccion"])
    return df


def main() -> int:
    """Ejecuta la extracción de mindicador.cl y guarda el snapshot Parquet."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    fecha_extraccion = datetime.now(CHILE_TZ).replace(microsecond=0)
    timestamp_slug = fecha_extraccion.strftime("%Y%m%d_%H%M")
    output_path = RAW_DIR / f"mindicador_{timestamp_slug}.parquet"

    session = build_session()
    try:
        logger.info("Consultando %s", URL_MINDICADOR)
        response = session.get(URL_MINDICADOR, timeout=20)
        response.raise_for_status()
        payload = response.json()

        df = parse_indicators(payload, fecha_extraccion)
        df.to_parquet(output_path, index=False, compression="snappy")
        logger.info(
            "Snapshot mindicador guardado en %s (%d filas, %d columnas)",
            output_path,
            len(df),
            len(df.columns),
        )
        return 0
    except Exception as exc:
        logger.exception("Error en extracción mindicador.cl: %s", exc)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
