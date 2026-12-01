# NTR01.2 / NTR01.2a — cierre: realización composicional local, STOP compartición (01/12/2026)
## Trazabilidad y recuperación
HEAD al iniciar cierre 8f37f82768a3789f91cf8293a0da72a13fcd44e6; CI in_progress/queued/waiting=0. STATE aún registraba STOP presupuestario anterior: se reconciliaron commits, árbol, enmienda, guardia, ocho evidencias y resumen; no se repitieron entrenamientos. Contrato [NTR01.2](../protocols/NTR01.2.md) 822f14bb y excepción específica aprobados. [Enmienda NTR01.2a](../protocols/NTR01.2a.md) f5fc8e6f, exclusivamente cap CPU240→360; [guardia](NTR01.2a_guard.md) 7d6ce0ae,9/9. Fallo instrumental previo preservado. Driver f9734f69 blob b42510c7be26c3570c6c7399f6a920201a465425; dependencia .1 blob33efc4be25f7936ca9f76534a2756463c100d15c y agregador 1e3b21a0 blob55ab99b84ecc851ecf0e5aa998a87425f7ab3e0d sin cambios. No CI, GPU, descarga ni pago. PyTorch2.10.0+cpu, Python3.13.5, NumPy2.3.5, un thread determinista según guardia.
| Semilla | Commit evidencia | Blob | s |
|---|---|---|---:|
|61000|374be72e8570b5ea159bd89557ae60393b4da767|94eb5a2dff9db889450907442de83d2ebb5baba6|6.454575|
|61001|f624ed523c1b94811a48cbcd46c54e7ae2c50c66|43b41dccd657e64f8ccceb80d8b62e0a0c5f243f|5.788968|
|61002|ae3452d9ad07117c1154d55879fc243276ede378|7640cd8cfbcd10a5a0f639d85d51224a273b565f|6.079319|
|61003|31d63a30d1e031eeb8c9ed61823aab418c22db8c|87349ac93fa2c42f42b24e353533f9e5da61118b|6.045259|
|61004|8558dc3d85f5da5f44f24447efb14fd8a20c11d8|23c9a7aa6ed47f1dce634dcbf928d413b04d4960|6.049733|
|61005|0099a791e7954b07551f76775494657027a22c7e|c9031867f7309003a3b8299cbca6db2c5a843950|5.889607|
|61006|e44b2af1c611d971eafe1c883b36c006efe11303|c030442c7cda7ea2b43588f1ae7c9fb77a36a72b|6.413871|
|61007|15caaddd0e495040e8f4e81565f0a4deaee187bf|8932879f9f14a2ca28203cd7813c0bb545289534|5.939992|
Raw NTR012_world_<seed>.json.gz.b64, SHA256 JSON y costos por mundo en [resumen](NTR01.2_summary.json) 8f37f827 blob b68fd25750776db9dc708eb087fa5b0cd1d93cdb. Raw verificados al transferir; en cierre se cotejó listado y resumen, no se volvió a ejecutar agregador. 61003 commit intermedio7ad1e545 contenía mensaje de error de Library, reemplazado por raw preservado en31d63a30 con blob exacto, sin rerun; no ocultar error histórico. 61000 recuperado de evidencia posterior a STATE obsoleto, no duplicado. 8 mundos,32 runs neuronales,16 referencias,110592 actualizaciones neuronales,55296 exposiciones de referencia,2832 comprobaciones agregador. 48.661322810s desarrollo + .572296701s controles=49.233619511s contabilizados (no tiempo de IO/importaciones; sin medir RSS físico). No tratar consultas ni brazos como sujetos.
## Resultados de desarrollo, no confirmatorios
Porcentajes medios por mundo. Transferencia conjunta: 144 consultas inéditas A/B/AB/BA por mundo, no confundida con cruzada AB/BA.
| Brazo | A simple pre | A inédita pre | A inédita post | B inédita post | Cruzada | Transferencia |
|---|---:|---:|---:|---:|---:|---:|
|FACT|100|100|100|100|100|100|
|LITERAL|100|16.667|16.667|16.667|16.667|16.667|
|SHARED|100|100|100|100|100|100|
|ISOLATED|100|100|100|100|100|100|
|FIXED-W|86.806|22.917|15.278|26.389|19.329|19.705|
|RNN.10|76.389|36.806|18.056|33.333|16.204|18.576|
SHARED logloss conjunto .026236 nats, ISOLATED .012804, FACT0, LITERAL ln6, FIXED-W2.377992, RNN3.722798. SHARED acierta también 905/905 no conmutativas (8*113.125); purga idéntica. Todas W_A permanecen idénticas durante B por disyunción. E/D cambian en B en los ocho mundos, pero intercambio E/D postA no cambia exactitud de ningún grupo de transferencia en ninguno. No confundir exactitud con probabilidades.
| Contraste causal SHARED | Media pp | IC descriptivo pp |
|---|---:|---|
| Restaurar W inicial |84.809|[82.910,86.708]|
| Ventaja frente FIXED-W |80.295|[76.445,84.145]|
| Restaurar operador selectivo |80.512|[75.782,85.243]|
| Restaurar segunda transición |83.594|[77.419,89.769]|
| Restaurar E/D inicial, A inédita |0|[0,0]|
| Restaurar E/D inicial, B inédita |.694|[-.948,2.337]|
Invariancia de consultas sin operador lesionado comprobada, estructural por diseño. Lesión puede perturbar compatibilidad de coordenadas; controles congelados e intervención posicional corroboran dependencia de W, no semántica única. Gates funcionales y causales W PASS descriptivo; E/D cambio PASS; dependencia E/D A y B FAIL (<5pp cada uno), 11/13 booleanos verdaderos. Gate combinado FAIL. ISOLATED iguala SHARED sin aprender E/D, incluso logloss menor. No evidencia de necesidad funcional de E/D en exactitud bajo este banco; no se prueba que E/D sean inútiles en general o que toda información resida solo en W. Compartición por posición impuesta, identidad de operador y fronteras públicas; mapas aprendidos, ley de composición no descubierta. No replay ni actividad residual necesaria; purga no demuestra consolidación, dinámica reiniciada por consulta no satisface R-ACT-I3c.
## Decisión
STOP NTR01.2 y cerrar excepción propia. Conservar testigo local de adquisición y reutilización composicional causal, sin afirmar superioridad frente a FACT ni retención general ni resolución de G05/R-ACT-I3c/G09. No abrir evaluación62000..62015 (NO EJECUTADA), 40000..40015,38000..38031 ni reservas históricas. No tuning, nuevos modelos o ampliación de excepción. Valor marginal de otra variante del mismo banco bajo: capacidad de separar W por operador protege A por diseño y FACT alcanza techo. Pregunta siguiente: interferencia identificable con aprendizajes compatibles que actúan sobre los mismos grados de libertad, capacidad de conservar lo vigente y adquirir/modificar lo nuevo. Revisión estratégica separada, sin ejecución. Auditoría propia, no independiente; cobertura histórica binaria parcial.