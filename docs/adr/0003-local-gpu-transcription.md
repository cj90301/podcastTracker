# Configurable Local GPU Transcription

Use faster-whisper (CTranslate2) as the default transcription backend on the operator's
Windows NVIDIA machine, with OpenAI available through an explicit override. Episode Analysis
and Daily Digest generation remain on OpenAI.
Issue #78 selected large-v3 as the local model after comparing four recent episodes on the
operator GPU. Medium is the documented lower-memory fallback. Issue #82 validated the CUDA
path on the operator machine, and issue #84 makes local transcription the default. OpenAI
remains available through an explicit backend override. Company-name accuracy matters more
than decoder speed.

Both backends retain ordered twenty-minute segments, independent bounded retries, run logs,
and cost metadata. Local transcription records zero API cost and normalizes text through
OpenCC by default. Models are reused within the process. Windows loads optional pip CUDA
runtime DLLs before CTranslate2; deployment scripts and scheduled tasks do not change.

Paid API fallback must be explicitly opted into, never implicit. Segment fallback is deferred
to #83. This extends ADR-0002's local-first direction
without changing ADR-0001's storage decision or the transcript quality gate.
