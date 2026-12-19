# Task 005 — M0 model candidates

## Goal

Name pinned embedding, local-generation, and TTS candidate profiles before M2 while preserving Orion's provider-neutral interfaces and architecture.

## Acceptance criteria

- [x] Read `SPEC-v0.1.md`, `WORKFLOW.md`, and GitHub issue #3.
- [x] Recommend pinned embedding, local-generation, and TTS profiles with exact revisions where practical.
- [x] Record license, approximate size, speed/quality notes, platform fit, and explicit uncertainty for each profile.
- [x] Keep recommendations behind existing provider-neutral interfaces; do not rewrite governing architecture.
- [x] Run relevant checks, commit work, push `m0/model-candidates`, and open a PR against `main` (do not merge).

## Checklist

- [x] Inspect requirements and existing interfaces.
- [x] Research and compare candidates.
- [x] Update implementation/documentation as needed.
- [x] Validate and review diff.
- [x] Checkpoint commits, push, and open PR.
- [x] Address Thufir's documentation adjudication: PR body, repository ADR, concrete GGUF digest, hosted TTS candidate, and cross-review handoff.

## Decisions

- Work only on `m0/model-candidates` in this worktree.
- Keep this task log current throughout the work.
- Issue #3 asks for candidate profiles before M2; Thufir adjudicates and August makes the architecture decision.
- The spec requires a local-first reproducible embedding reference, a separate local generation target, and hosted/local TTS behind one interface; exact supported TTS defaults remain an M3 gate.
- Candidate profiles are documentation-only deployment profiles. They do not change pack format, runtime contracts, or provider-neutral interfaces.
- Recommended embedding reference: `BAAI/bge-m3`, Hugging Face revision `5617a9f61b028005a4858fdac845db406aefb181`. MIT; 1024 dimensions; 8,192-token limit; multilingual; roughly 2.3 GB fp16 weights. Use dense embeddings first, normalized cosine/dot-product as the profile parameter; do not silently enable sparse/ColBERT modes. Strong fit for local reproducibility, with CPU/Apple performance expected to be slower than small English-only models. Exact throughput is unmeasured here.
- Recommended local generation candidate: `Qwen/Qwen3-30B-A3B`, Hugging Face commit `4722bf3abe8e7d738b55024485bca8fd9e9be658` (model metadata), Apache-2.0; 30.5B total / 3.3B active MoE parameters; 32,768 native context (131,072 with YaRN). Use a llama.cpp/Ollama-compatible quantized artifact, with quantization and GGUF SHA-256 recorded in the deployment profile. Approximate size: ~18–20 GB for a typical Q4 artifact, plus runtime/KV-cache overhead. Good Mac Studio Ultra-class quality/throughput candidate, but MoE memory bandwidth, context length, and citation discipline remain unmeasured; use deterministic decoding, smaller evidence budget, and smoke/critical-failure evals before approval.
- Recommended local TTS candidate: `hexgrad/Kokoro-82M` v1.0 at Hugging Face revision `f3ff3571791e39611d31c381e3a41a3af07b4987`, Apache-2.0 weights, 82M parameters, approximately 300 MB fp32 / materially smaller quantized or ONNX deployment. Pin voicepack hashes at implementation time. Lightweight and likely fast on Apple silicon; English-focused voice coverage and no author-specific clone are limitations. Inference code is MIT, while `espeak-ng` is GPLv3; distribution must preserve those notices. This is a local generic voice/offline reference, not the hosted recitation-trained clone or an approved author voice.
- TTS fallback candidate: Piper voice package, pinned per voice to an upstream `rhasspy/piper-voices` commit and its model card/license. Piper's engine is MIT, but voice/data terms vary (including non-commercial or unknown terms), so no voice is a supported default until a specific voice's provenance is reviewed. Very small ONNX models and excellent offline/CPU fit; quality/prosody and multilingual coverage vary by voice. Kokoro is the cleaner initial Apache-weighted candidate for English.
- Hosted TTS remains an interface-level candidate only until M3's consent/deletion/revocation test. Do not imply that a generic local TTS model supports voice cloning.
- Validation: `git diff --check` passed. `python3 reviews/claude/check.py` could not run its schema assertions because the environment lacks the optional `jsonschema` package; no source/runtime tests exist in this documentation-only worktree.

## Dead ends

- Exact “latest” revisions from mutable model `main` refs are not acceptable as pins; the full resolved commit and artifact hash must be captured when a lockfile/profile is implemented.
- A single model cannot be the normative embedding and generation baseline: §6.5 explicitly keeps embedding independent and fidelity approval deployment-specific.
- Piper cannot be recommended by repository license alone because voice-specific dataset terms vary.
- The Qwen GGUF SHA-256 is from Hugging Face LFS metadata for the pinned artifact; the binary was not downloaded locally, so the pin remains provisional until independently verified.
- Hosted TTS is concretely named as ElevenLabs Professional Voice Cloning with `eleven_multilingual_v2`; this is a provider candidate only, with consent/deletion/revocation gates and no adoption decision.

## Files touched

- `DECISIONS.md`
- `tasks/005-m0-models.md`

## Candidate evidence

- BGE-M3 model card: <https://huggingface.co/BAAI/bge-m3> (MIT; 1024 dimensions; 8192 sequence length; multilingual).
- Qwen3-30B-A3B model card: <https://huggingface.co/Qwen/Qwen3-30B-A3B> (Apache-2.0; 30.5B total / 3.3B active; context details).
- Qwen3 pinned metadata revision: <https://huggingface.co/Qwen/Qwen3-30B-A3B/blob/4722bf3abe8e7d738b55024485bca8fd9e9be658/Qwen_Qwen3-30B-A3B.json>.
- Kokoro-82M model card: <https://huggingface.co/hexgrad/Kokoro-82M> (Apache-2.0 weights; 82M; release history and dependency notes).
- Piper voice provenance warning: <https://github.com/Rotem12/piper-voices/releases> (voice-specific terms and pinned upstream examples).
- Qwen GGUF tree/LFS metadata: <https://huggingface.co/Qwen/Qwen3-30B-A3B-GGUF/tree/e4f67a52d4bd1ea8fa6a5da13e415a9c177aa723> (artifact size and SHA-256).
- ElevenLabs voice cloning and privacy: <https://elevenlabs.io/docs/eleven-creative/voices/voice-cloning/> and <https://elevenlabs.io/privacy-policy>.

## Handoff note

Read, research, and validation complete. `git diff --check` passes; the available Python checker is dependency-blocked by missing `jsonschema`. ADR and PR-body remediation are in progress on `m0/model-candidates`; the Qwen digest is a metadata pin pending independent download verification. Request Claude cross-review after push. August's adoption decision remains separate; PR must remain unmerged.
