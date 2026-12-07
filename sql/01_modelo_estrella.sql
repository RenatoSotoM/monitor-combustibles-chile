-- =============================================================================
-- 01_modelo_estrella.sql
-- Construye las dimensiones y tabla de hechos desde snapshots Parquet en data/raw/
-- =============================================================================

CREATE OR REPLACE TABLE dim_estacion AS
SELECT
    estacion_id,
    marca_id,
    marca_nombre,
    direccion,
    latitud,
    longitud,
    region,
    comuna,
    fecha_extraccion AS ultima_actualizacion_dim
FROM read_parquet('data/raw/cne_precios_*.parquet')
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY estacion_id
    ORDER BY fecha_extraccion DESC
) = 1;

CREATE OR REPLACE TABLE dim_indicadores AS
SELECT
    codigo,
    nombre,
    unidad_medida,
    fecha_indicador,
    valor,
    fecha_extraccion
FROM read_parquet('data/raw/mindicador_*.parquet');

CREATE OR REPLACE TABLE fact_precios AS
SELECT
    estacion_id,
    combustible_corto,
    combustible_largo,
    CASE
        WHEN UPPER(combustible_corto) IN ('93', 'A93') THEN 'Gasolina 93'
        WHEN UPPER(combustible_corto) IN ('95', 'A95') THEN 'Gasolina 95'
        WHEN UPPER(combustible_corto) IN ('97', 'A97') THEN 'Gasolina 97'
        WHEN UPPER(combustible_corto) IN ('DI', 'ADI') THEN 'Diésel'
        WHEN UPPER(combustible_corto) IN ('KE', 'AKE') THEN 'Kerosene'
        WHEN UPPER(combustible_corto) = 'GLP' THEN 'GLP'
        WHEN UPPER(combustible_corto) = 'GNC' THEN 'GNC'
        ELSE COALESCE(combustible_largo, combustible_corto)
    END AS combustible_base,
    clase,
    tipo_atencion,
    precio,
    unidad_cobro,
    precio_fecha,
    updated_at,
    MIN(fecha_extraccion) AS primera_extraccion,
    MAX(fecha_extraccion) AS ultima_extraccion
FROM read_parquet('data/raw/cne_precios_*.parquet')
GROUP BY
    estacion_id,
    combustible_corto,
    combustible_largo,
    combustible_base,
    clase,
    tipo_atencion,
    precio,
    unidad_cobro,
    precio_fecha,
    updated_at;
