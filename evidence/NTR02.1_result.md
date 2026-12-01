# NTR02.1 — cierre del diagnóstico de interferencia y coste (01/12/2026)
## Método y evidencia
Contrato [NTR02.1](../protocols/NTR02.1.md) f14bb4e1 aprobado explícitamente; [congelación](NTR02.1_pre_execution.md) 28b4c779; driver d1d63cd5 blob b71612e33d4c0c77df77908fc1ff3a67b2df1b3b, agregador e8708fe9 blob b6697c132a5d87133469fa4e3d7ef8e5a0820562, ambos congelados y releídos antes de datos. [Guardia](NTR02.1_guard.md) 45fa89e7: preflight161/161, fixture35/35, complemento20/20, proyección33.261194s<360s. Runtime Python3.13.5/NumPy2.3.5/OpenBLAS0.3.30 thread1. 16 mundos66000..66015, cuatro condiciones (d16/64 y rho0/.7071) y cuatro brazos, 256 ejecuciones de brazo, 81920 actualizaciones de predictores lineales; no campaña de red neuronal ni entrenamiento profundo. Misma cinta por condición, Q/z/coeficientes pareados entre rho, comprobaciones por hash antes y después de cada brazo. 16 mundos son las unidades independientes, no 64 casos ni 256 brazos. No se cambió tasa, tamaño, regularización, rango, umbrales ni calendario.
Raw exactos releídos GitHub después de cada lote:
| Semilla | Commit | Blob |
|---|---|---|
|66000|5461a24e|c97896c7addc751e70e335c3bc7a2a0911fa5a5b|
|66001|18f1818f|d2dba228b8c5ddc14b403a8f014c0123697674ef|
|66002|6b69ffd2|78de98f000dfd60dfd8a961066c962dea5c831fe|
|66003|53f6bf13|474ed81547f137e3fb89fb52a49d66d4690e5a78|
|66004|c3dde224|3d03dde2a0869c0703dbbe0ca6ec9bed98c6efa6|
|66005|1974968d|b66ed22fb2b9f66fb426f32bdbd5da605720c54c|
|66006|5ec41637|19e5c34df5c6676213dd6b2329401138352f6c1c|
|66007|597a639b|925796d42d1be54e9ac837a3d2993d5e365d06a5|
|66008|26f1d4ee|4c22172eac90addbe422a91531b0c7ea0e5b1807|
|66009|4222b4f8|d1b71c72de81869636b63d01c5856bf8f79d5c19|
|66010|f088ad08|b50632a462b02e34d08da41f7a066bdfc272a820|
|66011|1b235db7|7a5a8f9e604237d0f57b2538dd679c7333ab8f57|
|66012|4ce1d153|7ec7a21ab8b76566e141197a9fac763b646af0fb|
|66013|d0977c56|109b0721602c0650f66e21ce4962178c0e887f19|
|66014|2fb88e45|f50f96f3782efeb04c135278c4c8fd2ede6446f5|
|66015|370061b8|86019a18c4448bb42d04d2bb177ced1a4e7c4635|
Datos por mundo NTR02_world_<seed>.json.gz.b64: Q exacta, z, hashes de coeficientes/cintas/probes, predicciones pre-update, w por checkpoint, hashes de auxiliares, trazas de NMSE y gradientes durante B, métricas y coste. Cintas reconstruibles por PCG y Q guardada; no se duplicaron matrices completas de entrada ni auxiliares completos, no afirmar reproducción byte exacta entre BLAS/plataformas. [Resumen agregado](NTR02_summary.json) acb670fe blob5a4510c9e2856892e0cc8d11e5c56cc45028a82b; [completo](NTR02_summary_full.json.gz.b64) 86d641d9 blob23eadbf4adda4342a6cb9ec1df088586f6377515 (JSON descomprimido318295B, Git blob7a0c4b7b39564cf74222f3c435b852472b1aa5bd), 4864 comprobaciones. [Ledger](NTR02_execution_ledger.jsonl) 73d282f5 blobf715b2425b2f89111a41bb4ca7d7bc68dfe77a63, [wrapper de ejecución](../experiments/ntr02_run_remaining.py) cfc04c76, guardia de no repetición y cálculo acumulado, archivado después de ejecución; no selecciona resultados ni altera driver. Controles .747925053s; mundos 4.796411261s incluyendo serialización final medida (4.467518587s internos); total contabilizado5.544336314s. Excluye IO externo, arranque/importaciones, overhead de exportación de controles y agregación/transferencia documental; tiempo transcurrido de cálculo, no tiempo CPU físico exacto; sin RSS. Sin CI/pago/GPU.
## Resultado prospectivo
NMSE (MSE normalizado por potencia teórica de y), medias por mundo. Columnas A pre, B post, A post, aumento A, MIX post y conteo de mundos que cumplen cinco gates. Ver IC descriptivos en agregado.
| d | rho | Brazo | A pre | B post | A post | ΔA | MIX post | n/16 |
|---|---|---|---:|---:|---:|---:|---:|---:|
|16|0|NLMS|.00016073|.00021287|.00016073|0|.00020176|16|
|16|0|DIAG|.00010016|.00254585|.11226525|.11216509|.02596195|0|
|16|0|RLS|.00000269|.00000211|.00000269|0|.00000227|16|
|16|0|FD8|.03819089|.02208877|.15098917|.11279829|.04732291|0|
|16|.7071|NLMS|.00016073|.00023452|.97557668|.97541595|.40758916|0|
|16|.7071|DIAG|.00010016|.00221667|.88725205|.88715189|.38988494|0|
|16|.7071|RLS|.00000269|.00000754|.00001179|.00000910|.00001844|16|
|16|.7071|FD8|.03819089|.05867170|.94212467|.90393379|.43709072|0|
|64|0|NLMS|.00023083|.00032815|.00023083|0|.00030672|16|
|64|0|DIAG|.00023417|.00392742|.02998450|.02975034|.00877311|0|
|64|0|RLS|.00000220|.00000242|.00000220|0|.00000237|16|
|64|0|FD8|.08589046|.09722613|.12541927|.03952881|.11087903|0|
|64|.7071|NLMS|.00023083|.00025837|.94513404|.94490321|.38382832|0|
|64|.7071|DIAG|.00023417|.00345450|.89863504|.89840087|.38335973|0|
|64|.7071|RLS|.00000220|.00000763|.00001028|.00000808|.00001783|16|
|64|.7071|FD8|.08589046|.13340352|.73765012|.65175966|.47566146|0|
Oportunidad NLMS 16/16 en d16 y d64; diferencia pareada de aumento NMSE A rho solapado vs ortogonal .975416 IC[.904672,1.046160], .944903 IC[.890211,.999596]. No truncar IC de NMSE, no es tasa de aciertos. RLS cumple todas cuatro condiciones, solución ridge con error mínimo; controles de ortogonalidad NLMS y ridge exacto PASS. DIAG falla incluso rho0: la métrica diagonal induce actualizaciones que no necesariamente preservan subespacios ortogonales en coordenadas densas. FD8 falla adquisición/retención; ell8 es elección fijada, no demuestra que toda compresión falle. Comparación apoya utilidad de correlaciones completas frente a las aproximaciones ensayadas, no identifica causalmente necesidad universal de covarianza completa (diferentes reglas de actualización); no confundir DIAG con MESU.
Recursos persistentes d64 incluido header: NLMS640B, DIAG1152B, FD84808B, RLS33408B. DIAG ratio3.4483% de memoria RLS, tiempo mediano pareado .551810; FD8 ratio14.3918%, tiempo1.827002; ambos cumplen márgenes de coste pero fallan funcionalidad. No ajustar ell/tasa/cap. RLS O(d²), no evidencia de que 33KiB sea excesivo para Nilo ni medición de coste de red completa.
## Decisión
PASS diagnóstico de oportunidad e instrumento, RLS PASS hito estacionario lineal, DIAG/FD8 FAIL conjunto, STOP familia por solución de referencia suficiente. No abrir confirmación67000..67015 ni otras evaluaciones o reservas; no tuning, no MESU por inercia ni red nueva. Resultado no confirmatorio, no prueba retención continua con dinámica, crédito temporal, composición ni bioplausibilidad. No declarar superioridad neuronal. NTR01.2 local composición y NTR02.1 local conservación son resultados diferentes y no una arquitectura integrada. Próxima pregunta posible: revisar conocimiento obsoleto sin destruir conocimiento válido, preservando composición y recursos; requiere diseño/autorización nuevos, no repetir NSR ni banco saturado. Auditoría propia, cobertura histórica binaria parcial.