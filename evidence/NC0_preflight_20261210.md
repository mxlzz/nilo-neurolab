# NC0 — inventario fijado y preflight parcial (10/12/2026)
Corte de referencias 523cb7b2c80027b6202341163b4636eceefb4318. Inventario por API de contenidos GitHub, no descarga ni ejecución de archivos. Blobs:
- kernel E01: 0d836ccc88080c131829414c40e670854481a65d
- brain_reference: b957f3345400079c3a65bbb1bd421e99f6675013
- reference R0: acb35c9fb11ff1e06db96fb460d9c2bbcfc0bf40
- plastic_reference: 86091456c95f9a993d359492d38aefcb4d079b29
- temporal_reference: 506083fa6086695662428737a7009d63b8951d22
- predictive_reference_v3: e9e28e74cc0d05a46cc06be320f8896d50b10310
- adaptive_reference_v4: 79657eacfffd87c9662c74212270d1d7388c0530
- credit_reference_v5: b819c391f13fec883d7325ea59c592f9f15492a4
- unified_reference: 9e83ce68d381b2e4b3d0a34d588c8ab7c231c994
- history_reference: a4fe54afeff0ed99ab6d3b03c7881832f39d0166
- selective_history_reference: bddf9367e883317d7ed4ff276b253f8945d93026
- synaptic_history: 31490307929ee73bfd1f5b60a2689d00d60586a9
- belief_reference: 2089c7f734b53af8896e106959cf420f25916ed0
- transition_reference: 27c794b399bd79b54eb9238b0d36d374a91c6b63
- predictive_value_reference: a858e42f125fd23635ba4edb188012455c22d580

## Matriz preliminar (documental)
| Referencia | Flujo/acción | Aprendizaje/feedback | Persistencia y límite |
|---|---|---|---|
| R0 | vector 4, observe/decide | finish inmediato, None no actualiza | READY/EMPTY; no retardo, acción binaria |
| CR3 | tick/emit binaria | feedback None conserva pendiente; 0 cierra | incluye pendiente, sin RNG interno |
| CR5 | cue/emit/observe/advance, 1–3 emisiones | feedback agregado, None distinto de 0 | snapshot; política no lee historia (CR6) |
| CR7 | write/cue/emit/observe/advance, 1–3 | predicción EMA y valor LMS | latch diseñado, write explícito |
| CR8 | token/cue/emit/observe | puerta software adquirida | trazas redundantes; almacenamiento selectivo global no demostrado |
| CR9 | seis tokens para cue3; otras cues cero tokens | lectura sináptica plástica, predictor/valor software | snapshot; reset público; no prefijo arbitrario |
| RECOLLECT | do_step(observation,reward) acción one-hot; dimensiones configurables | SARSA, recompensa numérica por paso, etiquetas; None no soportado por compute_delta | pickle no autorizado; RNG global, no snapshot completo aislado verificado; learning off incompleto |
La interfaz neutral NC0 no puede traducirse de forma idéntica a todas las referencias; no rellenar ausencia con recompensa cero entrenable, no sintetizar etiquetas ni fronteras privilegiadas. No declarar equivalencia, adaptar sólo intersección pública.

## Preflight externo
RECOLLECT ref fb96397bceee82ff1d21112f16e9b11a793f0857, conector confirmó source 43adfd4ff7c4a763417c75b0c2492eae7a997440, LICENSE 0129abc5091c5f370ac3b4b84dca50d27830ab5d MIT, README 27f50d645cb9fbc8e4dae0477cc8a32e4e9c46dd. Inspección estática: import numpy/rand/pickle/logging; actualización de gate depende beta_gate, set_learning off sólo pone beta=0; RNG global, save_network escribe pickle; no cargar ni usar pickle. compute_delta requiere reward numérico, no simular None con cero. No inferir invalidez de paper.
Entorno local: Python3.13.5, NumPy2.3.5, libseccomp disponible; unshare -n falla Operation not permitted, curl raw.githubusercontent.com falla DNS, descarga asistida no disponible y open raw inaccesible. No se obtuvieron bytes del fuente en runtime, ni se verificó aislamiento de ejecución; NO EJECUTADO RECOLLECT y fixture, no gasto, no instalación, no CI, no cohortes. Cap600s no consumido por ejecución de modelo; pruebas de entorno no cronometradas integralmente, no afirmar saldo exacto. Bloqueo de preflight externo en este entorno, no resultado científico ni STOP definitivo de candidato.
Próxima unidad: completar banco común y contrato de adaptadores de forma independiente; evaluar transporte por base64 de bytes fijados vía conector y aislamiento verificado (no asumir libseccomp suficiente) o declarar STOP técnico CR11 si no factible en cap. No repetir descarga/namespace por inercia. No adopción, no NC0 completa. Autoverificación.
