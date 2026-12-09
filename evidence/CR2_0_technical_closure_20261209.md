# CR2.0 — PASS_TECHNICAL_REFERENCE_V0 (09/12/2026)

Contrato prospectivo [CR0–CR1, CR2.0](CR0_CR1_reference_strategy_20261209.md) commit ea213563c310aa771d1a1b2358e0c45effaaf6eb blob dc36108fc0e5f15f8519ca3fade33c01be38a695; aprobación delegada de ingeniería, cap 30s wall local, sin reapertura experimental. Sustrato E01 kernel blob 0d836ccc88080c131829414c40e670854481a65d y WTA E02 circuit blob df1210f342f29a42d2ae1e01f32f808f880be7a8, intactos. Adaptador [brain_reference.py](../neurocore/brain_reference.py) commit ffc15e7f0b5b8f10e4895d63e1cef811ab1512e1 blob b957f3345400079c3a65bbb1bd421e99f6675013. [Fixture](../tests/test_cr2_technical_reference.py) commit 033b80560a3c019d7b21898e3996515e182e15dd blob ffac6982bf57e30bcd9aa466ad3bfe60f5cf3535. Código/fixture congelados y releídos antes de prueba; cuatro archivos copiados a entorno temporal y Git blob exacto de cada uno cotejado antes de importar. Python3.13.5. Sin instalaciones, CI, pagos, semillas, experimentos científicos ni datos privados.

## Ejecución
Comando desde raíz: PYTHONPATH=. /usr/bin/time -f 'wall_s=%e maxrss_kib=%M exit=%x' timeout 30s python tests/test_cr2_technical_reference.py
Salida íntegra de la verificación (stdout+stderr, incluye preflight):
```
Four exact Git blob hashes verified
test_errors_and_tie (__main__.TechnicalReferenceTest.test_errors_and_tie) ... ok
test_persistence_and_causal_order (__main__.TechnicalReferenceTest.test_persistence_and_causal_order) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.001s

OK
wall_s=0.98 maxrss_kib=97296 exit=0
```
2/2 tests técnicos, una fixture determinista de cuatro nodos y variantes de configuración; no dos mundos ni prueba de generalización. Causalidad temporal del kernel: entrada200, salida inactiva primer tick, A200/B99 segundo tick, recurrencia mantiene salida A al cuarto tick sin estímulo. Snapshot restaurado exacto, continuación igual, instancias aisladas, inspección/decisión/None no mutan, recompensa0/1 y estímulos inválidos rechazados, configuración/tie incompatibles rechazadas, WTA con empate abstain/first comprobada. No aprender ni probar retención de aprendizaje. Tiempo externo .98s incl arranque, tiempo unittest .001s, RSS 97296KiB del proceso no memoria del cerebro; traslado/documentación no medidos como cálculo. Prueba en copia exacta de cuatro fuentes, no suite completa del repositorio ni prueba de sus inicializadores de paquete; verificar integración del árbol en siguiente hito antes de declarar distribución ejecutable. No prueba exhaustiva de snapshot malformado ni seguridad, configuración debe recrearse externamente; no guardar código de terceros.

## Decisión
Adoptar CR2.0-v0 como sustrato de ingeniería estable (no cerebro que aprende). Configuración explícita de neuronas/sinapsis, reloj, actividad, selección, persistencia e inspección. Rechaza reward real a propósito; no imponer API a Nilo. No se reescribe kernel, no tuning miniC1. Próximo hito CR2.1–CR3.0: diseñar y ejecutar, previa aprobación crítica de nueva campaña N, un único banco agrupado de adquisición, actividad sin recompensa, aprendizaje adicional, revisión y crédito demorado, sobre v1 con regla local de tres factores y controles. Usar la misma interfaz y estado continuo, mantener comparadores tabulares/probabilísticos apropiados y medir oportunidad antes de entrenar. No asumir que regla de tres factores sea suficiente; E05 negativo para distractores. Separar crédito temporal de retención y declarar criterios originales sin modificarlos. Contrato, ecuaciones, baselines, casos, semillas nuevas, presupuesto y STOP fijados antes de datos; si no hay contraste discriminante, no ejecutar. Reutilizar primitivas existentes solo si semánticas compatibles; no usar reservas ni excepciones agotadas. H parcial y G05/R-ACT-I3c/G09 abiertas. Auditoría propia, CI/archivo histórico parciales.
