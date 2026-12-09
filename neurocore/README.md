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
