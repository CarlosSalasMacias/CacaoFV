# Cambios de la versión 0.6

## Relativización robusta
Un solo hogar extremo comprimía al resto con el mínimo-máximo muestral. Ahora el método principal (`pregrado.relativizacion` en `configuracion.json`) es **robusto**: E1, E2 y A2 usan los percentiles 5 y 95 de todos los hogares elegibles y se recortan a ese rango; los ordinales y conteos mantienen el mínimo y máximo observados. Los límites nunca se calculan por grupo.

Como sensibilidad se recalculan las dimensiones y el índice con tres variantes: `minmax` (Sepúlveda et al., 2008), `robusta` y `escala_fija` (límites teóricos de cada escala; un indicador constante no se excluye). Salidas nuevas: `sensibilidad_relativizacion.csv`, `sensibilidad_relativizacion_resumen.csv` (diferencia media C1−C0 descriptiva, rho de Spearman frente al principal, hogares que cambian de clase) y `valores_extremos.csv` (recortes y valores a más de 3·IQR; sirve para revisar digitación, no corrige nada). `parametros_relativizacion.csv` añade método, límites observados y usados, y recortes.

## Desfase de recuerdo
El periodo es fijo (2025-11-01 a 2026-10-31) y el trabajo de campo es posterior. `desfase_meses` mide los meses desde el cierre hasta la entrevista; si falta la fecha, el adaptador usa `today`, `start` o `_submission_time`. Una fecha anterior al cierre genera aviso. Nueva tabla `calidad_recuerdo.csv` y dos sensibilidades de BF en `sensibilidad.csv` (`bf_usd|desfase<=6m`, `bf_usd|con_registros`; umbral `recuerdo_max_meses`). Conviene intercalar entrevistas C0 y C1 en el calendario para que el desfase no difiera entre grupos.

## Regla C1 unificada
El adaptador coincide con el validador del motor: un hogar C1 necesita **al menos un** certificado con cobertura anual y total. Los certificados incorporados o parciales de ese hogar se importan con aviso; si ninguno cubre todo, hay error.

## Adaptador Kobo
Mensajes específicos para exportaciones vacías y con encabezados de etiquetas. Si se mezclan SIMULACION y una sola etapa real, se descartan las simulaciones y sus repeticiones con aviso; PILOTO+CAMPO o etapas vacías siguen siendo error.

## Reproducibilidad
`VERSION` vive en `esquema.py` (0.6.0). `ejecucion.json` incluye `version_app`, versiones de matplotlib y openpyxl y `huella_codigo` (SHA-256 de cada módulo, de `configuracion.json` y combinado). El diagnóstico de Shapiro solo se calcula cuando el diseño habilita inferencia. Pruebas automáticas en `.github/workflows/pruebas.yml`.

## Cómo exportar de Kobo
Descargar en **Tipo XLS**, con **«Valores y encabezados XML»** (no «Etiquetas»), **incluir todas las versiones** del formulario y **todas las hojas** (grupos repetidos). Exportar PILOTO, CAMPO y SIMULACION por separado.
