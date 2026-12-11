# NeuroCore — candidata interna 0.1 y perfil experimental NC2.1 (11/12/2026)

NeuroCore 0.1 conserva su [API](NC1_USAGE.md), código y validación NC1. [NC2.1 PASS local](../evidence/NC2_closure_20261211.md): perfil separado [experiments/nc2.py](../experiments/nc2.py), E01 cadena fija8/RLS contextual, memoria posicional adquirida en lectura y una traza pendiente; FULL=BUF. No arquitectura integrada ni release0.2. [NC2.2](../protocols/NC2_2.md) propuesta crítica, no autorizada. Referencias anteriores como historial.

# NeuroCore — candidata interna 0.1 (11/12/2026)

[Uso y API de NeuroCore 0.1](NC1_USAGE.md) · [Cierre NC1](../evidence/NC1_closure_20261211.md). Validación local T/F/P PASS, sin integración ni superioridad sobre tabla. Código `core_v01.py`; `python -m neurocore.core_v01` desde raíz. No memoria posicional general, crédito multiacción ni predicción causal de política. CR anteriores se conservan; siguiente [NC2](../protocols/NC2.md) propuesta, no autorizada. Las referencias y resultados anteriores siguen como historial.

# Neurocore — referencia funcional v2

Estado: R0.3 PASS técnico (07/12/2026), [cierre](../evidence/R0_3_closure_20261207.md). Dos variantes: FIR-SHARED-RECENT (predeterminada, lector compartido) y CTX-RECENT (control contextual). Algoritmo RLS de P1.1, sin cambio de ecuación; encoder y partición temporal diseñados. No constituye arquitectura neuronal integrada ni integración Nilo.

## Uso mínimo

Desde raíz del repositorio con Python3.13.5/NumPy2.3.5 (entorno verificado OpenBLAS0.3.30, 1 hilo; otras versiones no verificadas):

```python
from neurocore.reference import Reference

core = Reference()
core.warmup((1, 1.0, 0.0, 1.0))
core.observe((-1, 1.0, 0.0, 1.0))
tick, score, action = core.decide()
# El llamador proporciona recompensa escalar inmediata si existe.
core.finish(tick, reward=0.5)
core.observe((1, 0.0, 1.0, 1.0))
tick, score, action = core.decide()
core.finish(tick, reward=None)  # actividad sin actualización de aprendizaje
saved = core.snapshot()
restored = Reference()
restored.restore(saved)
```

Entrada x=(s,u1,u2,1), s +/-1, u unitario, floats finitos; lag interno de s, warmup sin acción. Observar, decidir y finalizar exactamente en ese orden. Una acción +/-1, score clipped [-1,1], empate numérico +/-1e-10 inclusivo elige +1; no redondear score. Reward None ausencia, 0 evento válido; rango [-.85,.85]. No feedback retrasado, no acción externa forzada, no multitarea concurrente. Snapshot bytes JSON canónico v2 con checksum (no autenticación), solo EMPTY/READY; no acepta v1 o variante/config diferente. No persistir snapshot durante fase pendiente. Cada instancia independiente. No API oficial de Nilo.

La regresión comprobó 16/16 cintas P1.1, 1,622,016 decisiones, 960 checkpoints y 18,800 arrays originales; max error score 2.220446049250313e-16, w/P max diferencia0 en checkpoints; 6,238 diferencias históricas de acción todas dentro del margen, 0 diferencias vs política v2 aplicada a score archivado. No significa igualdad exacta de acciones históricas, ni generalización fuera de P1.1. Recompensa antisimétrica invertible r=a*z; no crédito temporal, exploración o consecuencias causales. La separación FIR es impuesta, no aprendida; P puede malcondicionarse bajo exposición prolongada desigual. No garantía hardware/portabilidad indefinida. T01/T02 fixtures técnicos, no auditoría de seguridad. Logical READY FIR195B/CTX139B, snapshot fixture608/486B; no RAM de dispositivo. 

Ver [contrato R0](../protocols/R0.md), [política v2](../protocols/R0.2.md), [raw](../evidence/R0_3/result.json), [resumen](../evidence/R0_3/summary.json). No ejecutar tests sobre nuevos mundos ni repetir sin decisión justificada. Licencia raíz/gobernanza pendientes, no redistribución externa autorizada.

## CR2.1-v1 — núcleo plástico neuronal local (09/12/2026)

[PlasticReference](plastic_reference.py) amplía BrainReference (E01/E02 intactos); estado plástico y una decisión pendiente. [Contrato](../protocols/CR2.1_CR3.0.md), [cierre](../evidence/CR3_0_closure_20261209.md). Ejemplo de interfaz (no nuevo resultado):

```python
from neurocore.plastic_reference import PlasticReference, NeuronSpec, SynapseSpec

neurons = [NeuronSpec("X", kind="input", decay=255),
           NeuronSpec("D0", decay=255), NeuronSpec("D1", decay=255)]
synapses = [SynapseSpec("X", "D0", 128), SynapseSpec("X", "D1", 128)]
m = PlasticReference(neurons, synapses, ("D0", "D1"), (0, 1))
m.tick({"X": 255})
m.tick()
action = m.emit(u=1.0, v=0.0)  # decisión propia greedy; abrir elegibilidad
m.feedback(None)              # ausencia: conserva pendiente
m.feedback(1)                 # ejemplo de evento externo: cierra y actualiza
saved = m.snapshot()
peer = PlasticReference(neurons, synapses, ("D0", "D1"), (0, 1))
peer.restore(saved)
```

`decide()` lectura no emite evento; `emit(u,v)` admite dos salidas y exploración exógena, empate/fallback primero; no acción nueva mientras pending. `feedback(None)` no cierra ni aprende; 0 evento válido cierra sin modificación; ±1 actualiza pesos según regla y máscara. `inspect()` copia neuronal; `snapshot()` serializa pesos, configuración, estado, trazas y pendiente (sin RNG interno). `mode=ACT` primario, COACT/FIX/PERM controles. Plasticidad en aristas excitatorias con target candidato; reconstrucción de Brain cuando cambian pesos; no benchmark de escalabilidad. Contrato local F/C PASS16/16 funcional ACT, tabla exacta; memoria temporal de decisión, transferencia y crédito multiacción no probados. Sin integración Nilo ni licencia externa resuelta. Recuperar registros originales sin nueva campaña: `PYTHONPATH=. python experiments/cr3_archive.py restore evidence/CR3_0/archive.json <directorio-nuevo>` desde raíz. No reentrenar para reproducir archivo.

## CR4.2-v3 — representación predictiva y valor compartido (09/12/2026)

[PredictiveReference](predictive_reference_v3.py) reutiliza E01/E02 y PlasticReference v1, latch v2 generalizado. [Contrato](../protocols/CR4.2_contract.md), [cierre](../evidence/CR4_2_closure_20261209.md). Dos módulos persistentes: predictor 6 cues → 3 resultados sensoriales observables y lector recurrente 3 canales → 2 acciones; mapeo aprendido, categorías diseñadas. Ejemplo de interfaz (no resultado nuevo):

```python
from neurocore.predictive_reference_v3 import PredictiveReference
m = PredictiveReference()
z = m.cue(4)          # predicción anterior al resultado
m.observe(2)          # evento sensorial posterior, sin recompensa
z = m.cue(4)
a = m.emit(1., 0.)    # decisión del lector
m.observe(2)          # consecuencia sensorial real
m.feedback(1)        # evento externo escalar; ejemplo, no política de Nilo
saved = m.snapshot()
peer = PredictiveReference(); peer.restore(saved)
```

`observe(None)` cierra evento sensorial sin modificar pesos; no equivale a `feedback(None)` de v1 (mantiene acción pendiente). Para sondas: cue, greedy, observe(None), no emit/feedback. Un evento sensorial y una acción pendiente; estado separado, no reset externo entre experiencias. Snapshot incluye ambos módulos y trazas; fixture de restauración en pendiente, no contrato exhaustivo de seguridad. Modos FIXP/FIXV/PERM/DIRECT son controles, FULL primario. F/C PASS local12/12, exactitud tabular, transferencia a cues experimentados sin reward, no nueva prueba de memoria recurrente causal ni categorías autónomas, reorganización topológica o crédito multiacción. Archivo recuperable: `PYTHONPATH=. python experiments/cr4_2.py restore <directorio-nuevo> evidence/CR4_2/archive.json`. No repetir la cohorte. V0/v1/v2 conservadas; Rust diferido.

## CR4.3-v4 — adaptación continua por recencia (09/12/2026)
[AdaptiveReference](adaptive_reference_v4.py) hereda interfaz de v3 y reemplaza solo regla sensorial por EMA discreta (alpha1/8). `scores()` devuelve tres salidas enteras previas al resultado, normalizables para pronóstico marginal; WTA sigue igual. Snapshot v4 conserva ambos módulos y trazas, no compatible con snapshot v3 directamente. [Contrato](../protocols/CR4.3_contract.md), [cierre](../evidence/CR4_3_closure_20261209.md): F/C/U PASS local, 12/12 EMA=TAB=V3 F, U mejor en los 12 casos, sin ventaja conductual. Reorganización de vínculos funcionales, no de topología ni categorías autónomas. Una acción pendiente; no decisión probabilística. Archivo: `PYTHONPATH=. python experiments/cr4_3.py restore <directorio-nuevo> evidence/CR4_3/archive.json`. No reabrir cohorte. V0/v1/v2/v3 preservadas, Rust diferido.

## CR4.4-v5 — crédito agregado de tres acciones (09/12/2026)
[CreditReference](credit_reference_v5.py) amplía predictor v4 y lector E01 con 9 coeficientes firmados por slot/canal, error común LMS y proyección determinista a 6 pesos del lector. `emit(u,v)` almacena traza de canal activo/acción; `feedback(None)` no muta, feedback escalar válido exige exactamente tres emisiones (cero es objetivo observado, no ausencia); v5 no es drop-in v4. `snapshot()/restore()` incluyen cola y coeficientes; validación limitada a contrato. [Contrato](../protocols/CR4.4_contract.md), [cierre](../evidence/CR4_4_closure_20261209.md): F/A/C local8/8, paridad exacta tabular, TRACE F8/A0. Banco explícito software, no topología nueva ni crédito asíncrono general; v0-v4 preservadas. Archivo recuperable: `PYTHONPATH=. python experiments/cr4_4.py restore <directorio-nuevo> evidence/CR4_4/archive.json`. No repetir cohorte. Rust diferido.

## CR5.0 — referencia híbrida consolidada (10/12/2026)
[UnifiedReference](unified_reference.py) mantiene predictor EMA v4 y banco LMS v5; 1–3 emisiones por feedback, valor esperado software. [Contrato](../protocols/CR5.0_contract.md), [cierre](../evidence/CR5_0_closure_20261210.md). `cue(c)` abre observación, `greedy()` inspecciona política, `emit(u,v)` encola una acción por evento, `observe(y)` cierra evento (None sin actualización), `advance(n)` avanza ambos relojes cuando observación cerrada, `feedback(r)` cierra cola no vacía (None no cambia; cero es feedback válido). `inspect()` copia y `snapshot()/restore()` estado versionado. No ABI Nilo, no backend Rust ni API general de crédito asíncrono. F/A/U/C PASS8/8, paridad tabular, U sólo sondas sin refuerzo. [Archivo](../evidence/CR5_0/archive.json) recuperable: `PYTHONPATH=. python experiments/cr5_0.py restore <directorio-nuevo> evidence/CR5_0/archive.json`. V0-v5 preservadas; no repetir cohorte.

## CR6.0 — límite estructural de UnifiedReference
[Diagnóstico](../evidence/CR6_0_closure_20261210.md): scores() es fila de pesos del cue, greedy() no consulta H del lector; éste participa en elegibilidad. La propiedad de memoria temporal causal de v2 no está integrada en la selección CR5.0. Techo .5 en contraste emparejado vs .875 representable con historia, certificado analítico sin entrenamiento. Conservar CR5.0 local y v2; no declarar capacidad general.

## CR7.0 — referencia híbrida corregida por estado temporal (10/12/2026)
[HistoryReference](history_reference.py) reutiliza motor E01 y latch v2 generalizado, ecuación EMA v4 y LMS CR5.0 por slot/resultado/acción. [Contrato](../protocols/CR7.0_contract.md) y [cierre](../evidence/CR7_0_closure_20261210.md). `write(b)` estímulo público que modifica memoria recurrente; `advance(n)` ticks sin entrada; `cue(c)` abre observación y lee H sin borrarla; `scores(a)` predicción condicional, `greedy()` valor esperado; `emit(u,v)` emite; `observe(y)` actualiza filas y registra consecuencia pública de acción, None sólo si no emitida; `feedback(r)` agrega crédito de1–3 emisiones, None no muta, cero válido. Snapshot/restore versionado, no compatible directamente con CR5.0. F/H/A/P/U/C PASS local8/8, memoria neuronal diseñada causal, aprendizaje de predicción/valor software y TAB exacta. Sin aprendizaje del estado recurrente, no ABI Nilo. Recuperación: `PYTHONPATH=. python experiments/cr7_0_transport.py evidence/CR7_0/archive.compact.b64 /tmp/cr7_archive.json` y `PYTHONPATH=. python experiments/cr7_0.py restore <directorio-nuevo> /tmp/cr7_archive.json`. Preservar CR5.0 y v0-v5; no repetir cohorte, Rust diferido.

## CR8.0 — puerta selectiva adquirida (10/12/2026)
[SelectiveHistory](selective_history_reference.py) extiende HistoryReference sin modificar E01/CR7.0. `token(t)` recibe cualquiera de cuatro tokens públicos, `write(b)` externo rechazado; puerta por menor Brier prequential de dos modelos candidatos, EMA suavizada en acciones exploratorias; latch guarda bit de familia elegida. `cue(3)` consulta tras ambos tokens, otros cues neutral interno, `scores(a)`, `emit`, `observe`, `feedback` mantienen selección por valor esperado y crédito heredados. Snapshot/restore incluye ambos modelos, pérdidas y trazas auxiliares. [Contrato](../protocols/CR8.0_contract.md), [cierre](../evidence/CR8_0_closure_20261210.md), [manifiesto](../evidence/CR8_0/manifest.json): F/H/G/A/P8/8, U7/8, C PASS, TAB exacta, HIST suficiente. Puerta adquirida software, latch fijo causal; no plasticidad neuronal de representación. Recuperación: `PYTHONPATH=. python experiments/cr8_0.py restore 0 /tmp/cr8_restore/0 evidence/CR8_0/case_0.json` (i=0..7, directorio nuevo por caso), auditor offline sobre los 8. Preservar CR7/CR5 y anteriores. Rust diferido.

## CR9.0 — lectura sináptica aprendida de actividad temporal (10/12/2026)
[SynapticHistory](synaptic_history.py) compone E01 con HistoryReference TAB (EMA/LMS/valor esperado). Tres familias, cada una conserva el último bit en H, P→G tres pesos plásticos modulados por error Brier en exploración; lectura WTA de actividad G, decodificación H. 19 neuronas/33 aristas. `token(t)` recibe seis tokens antes de `cue(3)`, sin write externo; `advance(n)`, `scores(a)`, `emit`, `observe`, `feedback` mantienen semántica de ventanas 1–3, reset público de actividad al cierre de consulta (no parámetros). Snapshot/restore versionados. FULL no guarda cache software de bits, pero conserva todas las señales en actividad; no política de almacenamiento aprendida, predicción/valor software. [Contrato](../protocols/CR9.0_contract.md), [cierre](../evidence/CR9_0_closure_20261210.md), [manifiesto](../evidence/CR9_0/manifest.json). F/H/G/A/P6/6 U5/6 C PASS local, TAB exacta/HIST suficiente. Recuperar bundle: `python experiments/cr9_0_audit.py unpack evidence/CR9_0/bundle.b64 /tmp/cr9_bundle`; luego `PYTHONPATH=. python experiments/cr9_0.py restore 0 /tmp/cr9_restore/0 /tmp/cr9_bundle/case_0.json` para i0..5. Preservar CR8 y anteriores, sin Rust.

## CR10.0 — revisión de suficiencia (10/12/2026)
[Cierre](../evidence/CR10_0_closure_20261210.md): CR9 conserva tres señales en actividad y CR8 dos trazas auxiliares; no afirmar almacenamiento selectivo adquirido ni ahorro global. CR9 API exige seis tokens y reset público al cerrar consulta. Sin modificación de código/modelos ni nueva cohorte. Referencia simple identificable en familia simplificada; RECOLLECT externo prioritario, pendiente de prueba técnica/congelación, no dependencia ni candidato adoptado. [CR11.0](../protocols/CR11.0.md) propuesta crítica. Preservar CR9/8 y anteriores.

## NC (10/12/2026)
[Plan maestro](../NC_MASTER_PLAN.md) aprobado; NeuroCore es línea de ingeniería del mismo repo. CR8/9 y referencias anteriores intactas; aún sin API general ni release 0.1. [NC0](../protocols/NC0.md) en curso, [banco preliminar](../protocols/NC0_bank_draft.md) no ejecutado.

## NC0 cierre (11/12/2026)
[NC0](../evidence/NC0_closure_20261211.md) cerrada documental/analítica, CR11 STOP técnico externo sin ejecución. [NC1](../protocols/NC1.md) propone E01/CR3 como base incremental y EMA CR7 predictor informativo; no código nuevo de motor, no reemplaza CR8/9. Cap nuevo pendiente de aprobación. No se ha liberado 0.1.
