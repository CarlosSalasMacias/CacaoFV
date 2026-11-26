# Cambios de la versión 0.6

## Relativización robusta
Un solo hogar extremo comprimía al resto con el mínimo-máximo muestral. Ahora el método principal (`pregrado.relativizacion` en `configuracion.json`) es **robusto**: E1 y E2 usan los percentiles 5 y 95 de todos los hogares elegibles y se recortan a ese rango; los ordinales y conteos (incluido A2, un conteo con muchos ceros que P5–P95 volvería binario) mantienen el mínimo y máximo observados. Si P5 y P95 coinciden, o el indicador tiene menos de `n_min_percentiles` (21) valores válidos, se usan el mínimo y máximo observados (es el caso de un piloto de 8 hogares); el motivo queda en `parametros_relativizacion.csv`. La justificación sigue las recomendaciones sobre valores atípicos del manual de indicadores compuestos (OECD y JRC, 2008; cita en verificación). Los límites nunca se calculan por grupo.

Como sensibilidad se recalculan las dimensiones y el índice con tres variantes: `minmax` (Sepúlveda et al., 2008), `robusta` y `escala_fija` (límites teóricos de cada escala; un indicador constante no se excluye). Salidas nuevas: `sensibilidad_relativizacion.csv`, `sensibilidad_relativizacion_resumen.csv` (diferencia media C1−C0 descriptiva, rho de Spearman frente al principal, hogares que cambian de clase) y `valores_extremos.csv` (recortes por percentil, que no implican error, y valores a más de 3·IQR; sirve para revisar digitación, no corrige nada; se omiten variables con IQR nulo). `parametros_relativizacion.csv` añade método, límites observados y usados, y recortes.

## Desfase de recuerdo
El periodo es fijo (2025-11-01 a 2026-10-31) y el trabajo de campo es posterior. `desfase_meses` mide los meses desde el cierre hasta la entrevista; si falta la fecha, el adaptador usa `today`, `start` o `_submission_time`. Una fecha anterior al cierre genera aviso. Nueva tabla `calidad_recuerdo.csv` y dos sensibilidades de BF en `sensibilidad.csv` (`bf_usd|desfase<=6m`, `bf_usd|con_registros`; umbral `recuerdo_max_meses`). `calidad_recuerdo.csv` avisa si la mediana del desfase de C1 y C0 difiere en más de 3 meses. Conviene intercalar entrevistas C0 y C1 en el calendario para que el desfase no difiera entre grupos.

## Regla C1 unificada
El adaptador coincide con el validador del motor: un hogar C1 necesita **al menos un** certificado con cobertura anual y total. Los certificados incorporados o parciales de ese hogar se importan con aviso; si ninguno cubre todo, hay error. Además se exige que `area_saf_ha` no esté vacía para comprobar cobertura total.

## Adaptador Kobo
Mensajes específicos para exportaciones vacías y con encabezados de etiquetas. Si se mezclan SIMULACION y una sola etapa real, se descartan las simulaciones y sus repeticiones con aviso; PILOTO+CAMPO o etapas vacías siguen siendo error.

## Reproducibilidad
`VERSION` vive en `esquema.py` (0.6.0). `ejecucion.json` incluye `version_app`, versiones de matplotlib y openpyxl y `huella_codigo` (SHA-256 de cada módulo, de `configuracion.json` y combinado). El diagnóstico de Shapiro solo se calcula cuando el diseño habilita inferencia. Pruebas automáticas en `.github/workflows/pruebas.yml`.

## Cómo exportar de Kobo
Descargar en **Tipo XLS**, con **«Valores y encabezados XML»** (no «Etiquetas»), **incluir todas las versiones** del formulario y **todas las hojas** (grupos repetidos). Exportar PILOTO, CAMPO y SIMULACION por separado.

## Correcciones tras probar una exportación real de Kobo (2 simulaciones)

- **Selección múltiple homónima.** Kobo expande `beneficios_priorizados` y
  `dificultades_priorizadas` en columnas `pregunta/opción`; ambas tienen las opciones `NS` y
  `NR`. La versión 0.5 rechazaba por ello cualquier exportación XML real («columnas ambiguas»).
  Ahora las columnas de opción se descartan (el formulario ya calcula `benef_*` y `dific_*`).
- **Detalle de ventas descuadrado.** Si `n_ventas` no coincide con las filas de la repetición
  (p. ej. un envío editado en Kobo que conserva filas), se descarta el detalle de ventas de ese
  hogar con aviso, en lugar de bloquear todo el archivo. El descuadre de certificados sigue
  siendo un error, porque afecta a la clasificación C1.
- **NA estructural.** Kobo deja vacíos los `*_estado` de preguntas no relevantes.
  `pago_incluido_usd` (si la prima no es PARCIAL), `conv_bosque_ha` (sin conversión) y
  `n_aplic_plag` (sin plaguicidas) se registran como NA, no como faltantes sin motivo.
- **Duración.** El cálculo `duracion_min` del formulario depende del metadato `end` y llega
  vacío. Se reconstruye como fin − inicio − pausas; si es negativa o mayor de 240 min
  (formulario reabierto otro día) queda sin calcular, con aviso.
