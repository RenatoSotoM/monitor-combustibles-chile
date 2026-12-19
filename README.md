# monitor-combustibles-chile

Pipeline de datos end-to-end **$0 costo** en **Python 3.11, DuckDB, SQL y GitHub Actions** para monitorear diariamente los precios reales de combustibles en Chile, su carga tributaria efectiva y la velocidad de traspaso de las variaciones semanales de ENAP.

## El Problema que Resuelve

1. **Poder Adquisitivo Real:** El precio por litro publicado en pizarra oculta cuánto rinde realmente una carga estándar (ej. **$25.000 CLP**), cuánto corresponde a impuestos (**IEPC** indexado a la UTM + **IVA**) y cuántos litros se pierden o ganan al elegir la estación más cara vs. la más barata dentro de la misma comuna.
2. **Efecto "Cohete y Pluma":** Permite auditar con datos históricos si las estaciones de servicio y marcas traspasan más rápido las alzas anunciadas por **ENAP** ("suben como cohete") que las bajas ("caen como pluma").

## Arquitectura y Flujo de Datos

```text
APIs Públicas (CNE Bencina en Línea + mindicador.cl)
        │
        ▼  Python 3.11 (requests + pyarrow)
Snapshots Históricos Parquet (data/raw/*.parquet)
        │
        ▼  DuckDB + SQL Modular (01_modelo_estrella.sql + 02_metricas_negocio.sql)
Modelo Estrella & Vistas Analíticas (data/gold/*.parquet / *.csv)
        │
        ├──► Actualización automática de KPIs en README.md
        └──► Dashboard en Power BI / Streamlit
```

## Vistas Analíticas (Capa Gold)

- **`vw_data_quality`**: Audita cada registro y marca anomalías (`precio` nulo o fuera de rango `<= 500` / `>= 3000`, coordenadas nulas o fuera de Chile, y estaciones rezagadas sin actualización en más de 30 días).
- **`vw_poder_adquisitivo`**: Calcula litros reales por **$25.000 CLP**, desglose de **IEPC** (usando la UTM real de `mindicador.cl`) e **IVA**, y brechas en pesos/litros respecto a la estación más económica y más cara de la misma comuna.
- **`vw_brecha_autoservicio`**: Compara el precio promedio y porcentaje de ahorro entre modalidad `AutoServicio` y `Asistido` por región, comuna, marca y combustible.
- **`vw_cohete_y_pluma`**: Usa *Window Functions* (`LAG`) particionadas por estación, combustible y tipo de atención para medir variaciones reales de precio y cruzarlas con los anuncios semanales de ENAP (`data/enap_anuncios.csv`).

## KPIs Actualizados Automáticamente

<!-- KPI_START -->
**Última actualización:** `2026-12-19 12:38 -03`

### Salud del Pipeline (Data Quality)
- **Estaciones activas:** 1.800
- **Registros evaluados:** 20.442 (20.128 válidos / 314 anomalías filtradas)
- **Desglose de anomalías:** `rezago_mayor_30_dias`: 276, `precio_atipico`: 22, `coordenadas_invalidas`: 11, `precio_nulo | rezago_mayor_30_dias`: 5

### Resumen Nacional (último snapshot válido)
| Combustible | Registros válidos | Precio Promedio (CLP/L) | Mínimo (CLP/L) | Máximo (CLP/L) | Litros por $25.000 CLP (prom.) |
|---|---:|---:|---:|---:|---:|
| Gasolina 93 | 1.958 | $1.554 | $1.438 | $1.939 | 16.11 L |
| Gasolina 95 | 1.954 | $1.591 | $1.479 | $1.973 | 15.73 L |
| Gasolina 97 | 1.762 | $1.631 | $1.520 | $1.886 | 15.34 L |
| Diésel | 1.926 | $1.495 | $1.373 | $1.837 | 16.74 L |
<!-- KPI_END -->

## Ejecución Local

```bash
pip install -r requirements.txt
python src/extract_cne.py
python src/extract_mindicador.py
python src/transform_duckdb.py
python src/update_readme.py
```

## Estructura del Repositorio

- `.github/workflows/ingesta_diaria.yml`: Orquestación en GitHub Actions (08:00 y 18:00 hora de Chile).
- `data/raw/`: Snapshots históricos comprimidos en Parquet particionados por fecha y hora.
- `data/gold/`: Tablas del modelo estrella y vistas analíticas listas para Power BI / Streamlit.
- `data/enap_anuncios.csv`: Registro de variaciones semanales de ENAP (`fecha_anuncio`, `fecha_vigencia`, `combustible`, `variacion_clp`).
- `src/`: Scripts de extracción, transformación DuckDB y actualización de KPIs.
- `sql/`: Scripts SQL modulares (`01_modelo_estrella.sql`, `02_metricas_negocio.sql`).
