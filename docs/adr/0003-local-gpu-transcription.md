# Configurable Local GPU Transcription

Add faster-whisper (CTranslate2) as an optional local transcription backend on the operator's
Windows NVIDIA machine. Episode Analysis and Daily Digest generation remain on OpenAI.
OpenAI remains the default transcription backend until the model comparison in issue #78;
large-v3 is the provisional local model. Company-name accuracy matters more than decoder speed.

Both backends retain ordered twenty-minute segments, independent bounded retries, run logs,
and cost metadata. Local transcription records zero API cost and normalizes text through
OpenCC by default. Models are reused within the process. Windows loads optional pip CUDA
runtime DLLs before CTranslate2; deployment scripts and scheduled tasks do not change.

Paid API fallback must be explicitly opted into, never implicit. Segment fallback is deferred
to #83, and operator GPU acceptance to #82. This extends ADR-0002's local-first direction
without changing ADR-0001's storage decision or the transcript quality gate.
