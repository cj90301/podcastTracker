# Configurable Local GPU Transcription

Add faster-whisper (CTranslate2) as an optional local transcription backend on the operator's
Windows NVIDIA machine. Episode Analysis and Daily Digest generation remain on OpenAI.
Issue #78 recommends large-v3 as the local model after comparing four recent episodes on the
operator GPU. Medium is the documented lower-memory alternative. The recommendation remains
subject to the operator listening audit recorded in the evaluation. OpenAI remains the default
transcription backend until the operator cutover in issue #84. Company-name accuracy matters
more than decoder speed.

Both backends retain ordered twenty-minute segments, independent bounded retries, run logs,
and cost metadata. Local transcription records zero API cost and normalizes text through
OpenCC by default. Models are reused within the process. Windows loads optional pip CUDA
runtime DLLs before CTranslate2; deployment scripts and scheduled tasks do not change.

Paid API fallback must be explicitly opted into, never implicit. Segment fallback is deferred
to #83, and operator GPU acceptance to #82. This extends ADR-0002's local-first direction
without changing ADR-0001's storage decision or the transcript quality gate.
