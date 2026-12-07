-- =============================================================================
-- 02_metricas_negocio.sql
-- Vistas analíticas: Calidad de Datos, Poder Adquisitivo, Brecha AutoServicio
-- y Auditoría "Efecto Cohete y Pluma"
-- =============================================================================

-- 1. Calidad de Datos (vw_data_quality)
CREATE OR REPLACE VIEW vw_data_quality AS
WITH evaluacion AS (
    SELECT
        f.estacion_id,
        e.marca_nombre,
        e.region,
        e.comuna,
        e.direccion,
        e.latitud,
        e.longitud,
        f.combustible_corto,
        f.combustible_base,
        f.tipo_atencion,
        f.precio,
        f.unidad_cobro,
        f.precio_fecha,
        f.ultima_extraccion,
        DATE_DIFF(
            'day',
            f.precio_fecha,
            CAST(f.ultima_extraccion AT TIME ZONE 'America/Santiago' AS TIMESTAMP)
        ) AS dias_rezago,
        (f.precio IS NULL) AS err_precio_nulo,
        (f.precio <= 500 OR f.precio >= 3000) AS err_precio_atipico,
        (
            e.latitud IS NULL
            OR e.longitud IS NULL
            OR e.latitud NOT BETWEEN -56.5 AND -17.0
            OR e.longitud NOT BETWEEN -110.0 AND -66.0
        ) AS err_coordenadas,
        (
            f.precio_fecha IS NULL
            OR DATE_DIFF(
                'day',
                f.precio_fecha,
                CAST(f.ultima_extraccion AT TIME ZONE 'America/Santiago' AS TIMESTAMP)
            ) > 30
        ) AS err_estacion_rezagada
    FROM fact_precios f
    INNER JOIN dim_estacion e
        ON f.estacion_id = e.estacion_id
)
SELECT
    estacion_id,
    marca_nombre,
    region,
    comuna,
    direccion,
    latitud,
    longitud,
    combustible_corto,
    combustible_base,
    tipo_atencion,
    precio,
    unidad_cobro,
    precio_fecha,
    ultima_extraccion,
    dias_rezago,
    (err_precio_nulo OR err_precio_atipico OR err_coordenadas OR err_estacion_rezagada) AS es_anomalia,
    NULLIF(
        CONCAT_WS(
            ' | ',
            CASE WHEN err_precio_nulo THEN 'precio_nulo' END,
            CASE WHEN err_precio_atipico THEN 'precio_atipico' END,
            CASE WHEN err_coordenadas THEN 'coordenadas_invalidas' END,
            CASE WHEN err_estacion_rezagada THEN 'rezago_mayor_30_dias' END
        ),
        ''
    ) AS motivo_anomalia
FROM evaluacion;


-- 2. Simulador de Poder Adquisitivo ($25.000 CLP) e Impuestos
CREATE OR REPLACE VIEW vw_poder_adquisitivo AS
WITH utm_actual AS (
    SELECT valor AS utm_clp
    FROM dim_indicadores
    WHERE codigo = 'utm'
    ORDER BY fecha_extraccion DESC, fecha_indicador DESC
    LIMIT 1
),
precios_vigentes AS (
    SELECT
        q.estacion_id,
        q.marca_nombre,
        q.region,
        q.comuna,
        q.direccion,
        q.latitud,
        q.longitud,
        q.combustible_corto,
        q.combustible_base,
        q.tipo_atencion,
        q.precio,
        q.unidad_cobro,
        q.precio_fecha,
        q.ultima_extraccion
    FROM vw_data_quality q
    WHERE NOT q.es_anomalia
      AND q.unidad_cobro = '$/L'
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY q.estacion_id, q.combustible_base, q.tipo_atencion
        ORDER BY q.precio_fecha DESC, q.ultima_extraccion DESC
    ) = 1
),
impuestos AS (
    SELECT
        p.*,
        u.utm_clp,
        ROUND(25000.0 / p.precio, 2) AS litros_por_25000,
        ROUND(
            CASE
                WHEN p.combustible_base IN ('Gasolina 93', 'Gasolina 95', 'Gasolina 97')
                    THEN 6.0 * u.utm_clp / 1000.0
                WHEN p.combustible_base = 'Diésel'
                    THEN 1.5 * u.utm_clp / 1000.0
                ELSE 0.0
            END,
            2
        ) AS iepc_clp_litro
    FROM precios_vigentes p
    CROSS JOIN utm_actual u
),
con_iva AS (
    SELECT
        *,
        ROUND(((precio - iepc_clp_litro) / 1.19) * 0.19, 2) AS iva_clp_litro
    FROM impuestos
)
SELECT
    estacion_id,
    marca_nombre,
    region,
    comuna,
    direccion,
    latitud,
    longitud,
    combustible_corto,
    combustible_base,
    tipo_atencion,
    precio,
    precio_fecha,
    utm_clp,
    litros_por_25000,
    iepc_clp_litro,
    iva_clp_litro,
    ROUND(((iepc_clp_litro + iva_clp_litro) / precio) * 100.0, 2) AS pct_impuestos,
    MIN(precio) OVER (PARTITION BY comuna, combustible_base) AS precio_min_comuna,
    MAX(precio) OVER (PARTITION BY comuna, combustible_base) AS precio_max_comuna,
    ROUND(precio - MIN(precio) OVER (PARTITION BY comuna, combustible_base), 2) AS brecha_clp_litro,
    ROUND(
        (25000.0 / MIN(precio) OVER (PARTITION BY comuna, combustible_base))
        - (25000.0 / precio),
        2
    ) AS litros_extra_vs_min_comuna,
    ROUND(
        (25000.0 / MIN(precio) OVER (PARTITION BY comuna, combustible_base))
        - (25000.0 / MAX(precio) OVER (PARTITION BY comuna, combustible_base)),
        2
    ) AS brecha_max_litros_comuna
FROM con_iva;


-- 3. Brecha AutoServicio vs. Asistido
CREATE OR REPLACE VIEW vw_brecha_autoservicio AS
WITH base AS (
    SELECT
        region,
        comuna,
        marca_nombre,
        combustible_base,
        ROUND(AVG(CASE WHEN tipo_atencion = 'AutoServicio' THEN precio END), 2) AS precio_prom_autoservicio,
        ROUND(AVG(CASE WHEN tipo_atencion = 'Asistido' THEN precio END), 2) AS precio_prom_asistido,
        COUNT(DISTINCT CASE WHEN tipo_atencion = 'AutoServicio' THEN estacion_id END) AS estaciones_autoservicio,
        COUNT(DISTINCT CASE WHEN tipo_atencion = 'Asistido' THEN estacion_id END) AS estaciones_asistido
    FROM vw_poder_adquisitivo
    GROUP BY region, comuna, marca_nombre, combustible_base
)
SELECT
    *,
    ROUND(precio_prom_asistido - precio_prom_autoservicio, 2) AS brecha_asistido_vs_auto_clp,
    ROUND(
        ((precio_prom_asistido - precio_prom_autoservicio) / NULLIF(precio_prom_asistido, 0)) * 100.0,
        2
    ) AS pct_ahorro_autoservicio
FROM base
WHERE precio_prom_autoservicio IS NOT NULL
  AND precio_prom_asistido IS NOT NULL;


-- 4. Auditoría "Efecto Cohete y Pluma" (Window Functions + cruce ENAP)
CREATE OR REPLACE VIEW vw_cohete_y_pluma AS
WITH enap AS (
    SELECT
        fecha_anuncio,
        fecha_vigencia,
        combustible,
        variacion_clp
    FROM read_csv(
        'data/enap_anuncios.csv',
        header = true,
        columns = {
            'fecha_anuncio': 'DATE',
            'fecha_vigencia': 'DATE',
            'combustible': 'VARCHAR',
            'variacion_clp': 'DOUBLE'
        }
    )
),
variaciones AS (
    SELECT
        f.estacion_id,
        e.marca_nombre,
        e.region,
        e.comuna,
        f.combustible_corto,
        f.combustible_base,
        f.tipo_atencion,
        f.precio,
        f.precio_fecha,
        LAG(f.precio) OVER (
            PARTITION BY f.estacion_id, f.combustible_corto, f.tipo_atencion
            ORDER BY f.precio_fecha
        ) AS precio_anterior,
        LAG(f.precio_fecha) OVER (
            PARTITION BY f.estacion_id, f.combustible_corto, f.tipo_atencion
            ORDER BY f.precio_fecha
        ) AS precio_fecha_anterior
    FROM fact_precios f
    INNER JOIN dim_estacion e
        ON f.estacion_id = e.estacion_id
    WHERE f.precio IS NOT NULL
      AND f.precio_fecha IS NOT NULL
)
SELECT
    v.estacion_id,
    v.marca_nombre,
    v.region,
    v.comuna,
    v.combustible_corto,
    v.combustible_base,
    v.tipo_atencion,
    v.precio_anterior,
    v.precio,
    ROUND(v.precio - v.precio_anterior, 2) AS delta_precio,
    v.precio_fecha_anterior,
    v.precio_fecha,
    ROUND(
        DATE_DIFF('minute', v.precio_fecha_anterior, v.precio_fecha) / 60.0,
        2
    ) AS horas_desde_cambio_anterior,
    en.fecha_anuncio AS enap_fecha_anuncio,
    en.fecha_vigencia AS enap_fecha_vigencia,
    en.variacion_clp AS enap_variacion_clp,
    CASE
        WHEN en.fecha_vigencia IS NOT NULL
            THEN ROUND(
                DATE_DIFF('minute', CAST(en.fecha_vigencia AS TIMESTAMP), v.precio_fecha) / 60.0,
                2
            )
    END AS horas_traspaso_desde_enap
FROM variaciones v
LEFT JOIN enap en
    ON LOWER(TRIM(v.combustible_base)) = LOWER(TRIM(en.combustible))
   AND CAST(v.precio_fecha AS DATE) >= en.fecha_vigencia
   AND CAST(v.precio_fecha AS DATE) < en.fecha_vigencia + INTERVAL '7 days';
