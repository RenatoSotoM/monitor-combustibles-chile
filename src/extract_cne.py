"""Extracción de precios de combustibles desde Bencina en Línea (CNE)."""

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

URL_ESTACIONES = "https://api.bencinaenlinea.cl/api/busqueda_estacion_filtro"
URL_MARCAS = "https://api.bencinaenlinea.cl/api/marca"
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


def fetch_json(session: requests.Session, url: str, timeout: int = 30) -> list[dict]:
    """Descarga y valida la respuesta JSON desde un endpoint de la CNE."""
    logger.info("Consultando %s", url)
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data", payload) if isinstance(payload, dict) else payload
    if not isinstance(data, list) or not data:
        raise ValueError(f"Respuesta vacía o inesperada desde {url}")
    return data


def flatten_stations(
    estaciones: list[dict],
    marcas_map: dict[int, str],
    fecha_extraccion: datetime,
) -> pd.DataFrame:
    """Aplana las estaciones y su arreglo de combustibles a nivel fila."""
    rows: list[dict] = []
    for est in estaciones:
        marca_id = est.get("marca")
        marca_nombre = marcas_map.get(marca_id, "DESCONOCIDA")
        base = {
            "estacion_id": est.get("id"),
            "marca_id": marca_id,
            "marca_nombre": marca_nombre,
            "direccion": est.get("direccion"),
            "latitud": est.get("latitud"),
            "longitud": est.get("longitud"),
            "region": est.get("region"),
            "comuna": est.get("comuna"),
        }
        for comb in est.get("combustibles") or []:
            rows.append(
                {
                    **base,
                    "combustible_corto": comb.get("nombre_corto"),
                    "combustible_largo": comb.get("nombre_largo"),
                    "clase": comb.get("clase"),
                    "tipo_atencion": comb.get("tipo_atencion_nombre"),
                    "precio": comb.get("precio"),
                    "unidad_cobro": comb.get("unidad_cobro"),
                    "precio_fecha": comb.get("precio_fecha"),
                    "updated_at": comb.get("updated_at"),
                    "fecha_extraccion": fecha_extraccion,
                }
            )

    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError("El DataFrame aplanado de CNE resultó vacío.")

    df["estacion_id"] = pd.to_numeric(df["estacion_id"], errors="coerce").astype("Int64")
    df["marca_id"] = pd.to_numeric(df["marca_id"], errors="coerce").astype("Int64")
    df["latitud"] = pd.to_numeric(df["latitud"], errors="coerce").astype("float64")
    df["longitud"] = pd.to_numeric(df["longitud"], errors="coerce").astype("float64")
    df["precio"] = pd.to_numeric(df["precio"], errors="coerce").astype("float64")
    df["precio_fecha"] = pd.to_datetime(df["precio_fecha"], errors="coerce")
    df["updated_at"] = pd.to_datetime(df["updated_at"], errors="coerce")
    df["fecha_extraccion"] = pd.to_datetime(df["fecha_extraccion"])
    return df


def main() -> int:
    """Ejecuta la extracción de precios CNE y guarda el snapshot Parquet."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    fecha_extraccion = datetime.now(CHILE_TZ).replace(microsecond=0)
    timestamp_slug = fecha_extraccion.strftime("%Y%m%d_%H%M")
    output_path = RAW_DIR / f"cne_precios_{timestamp_slug}.parquet"

    session = build_session()
    try:
        marcas_raw = fetch_json(session, URL_MARCAS)
        marcas_map = {
            int(m["id"]): str(m.get("nombre", "")).strip()
            for m in marcas_raw
            if m.get("id") is not None
        }
        logger.info("Marcas cargadas: %d", len(marcas_map))

        estaciones_raw = fetch_json(session, URL_ESTACIONES)
        logger.info("Estaciones recibidas: %d", len(estaciones_raw))

        df = flatten_stations(estaciones_raw, marcas_map, fecha_extraccion)
        df.to_parquet(output_path, index=False, compression="snappy")
        logger.info(
            "Snapshot CNE guardado en %s (%d filas, %d columnas)",
            output_path,
            len(df),
            len(df.columns),
        )
        return 0
    except Exception as exc:
        logger.exception("Error en extracción CNE: %s", exc)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
