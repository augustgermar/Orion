# Architecture decision records

## ADR-005: M0 model deployment candidates

- **Status:** Candidate profiles recorded; adoption is explicitly deferred to August's architecture decision and the M2/M3 gates.
- **Date:** 2026-12-19
- **Owner:** August owns architecture; Thufir adjudicates this PR. This ADR does not transfer either authority.

### Context

Issue #3 asks for concrete profiles before M2. The profiles must remain behind Orion's provider-neutral embedding, generation, and voice interfaces. A candidate is not a supported default, a pack-format decision, or a fidelity approval.

### Decision / candidates

| Interface | Candidate and pin | License / provenance | Adoption caveat |
|---|---|---|---|
| Embedding | `BAAI/bge-m3`, Hugging Face revision `5617a9f61b028005a4858fdac845db406aefb181` | MIT; 1024 dimensions, 8192-token limit; source is the model card and pinned revision | Dense embeddings only for the first profile. Throughput and retrieval quality on the target Mac are unmeasured. |
| Local generation | `Qwen/Qwen3-30B-A3B`, model metadata revision `4722bf3abe8e7d738b55024485bca8fd9e9be658`; GGUF source `Qwen/Qwen3-30B-A3B-GGUF`, source revision `e4f67a52d4bd1ea8fa6a5da13e415a9c177aa723` | Apache-2.0; GGUF file `Qwen3-30B-A3B-Q4_K_M.gguf`, 18,556,685,824 bytes, artifact SHA-256 `0d003f6662faee786ed5da3e31b29c978de5ae5d275c8794c606a7f3c01aa8f5` | Provisional pin obtained from the Hugging Face model-tree/LFS metadata on 2026-12-19; the binary was not downloaded into this repository. Verify the digest after an independent download before use. Memory bandwidth, context behavior, citation discipline, and critical-failure performance remain unmeasured. |
| Hosted TTS | ElevenLabs Professional Voice Cloning, provider API model identifier `eleven_multilingual_v2` (voice ID is deployment-specific; no portable model revision) | Hosted proprietary service; candidate provenance is the provider's current voice-cloning and privacy documentation | Candidate only, not adoption. Require explicit author consent and authorization, provider terms review, deletion/revocation test, disclosure, and a fallback to text on revocation. Voice data and the hosted clone require provider-side deletion; Zero Retention does not remove the need to store the clone for cloning workflows. |
| Local TTS | `hexgrad/Kokoro-82M`, revision `f3ff3571791e39611d31c381e3a41a3af07b4987` | Apache-2.0 weights; MIT inference code; `espeak-ng` dependency is GPLv3 | English-focused generic voice, not an author clone. Voicepack hashes and deployment notices remain to be pinned. |

### Alternatives considered

- Smaller English embedding models were rejected as the reference profile because BGE-M3 gives a multilingual, local-first reference; the tradeoff is larger size and unmeasured Apple throughput.
- A single normative model for embedding and generation was rejected by SPEC-v0.1 §6.5; retrieval and generation remain independent deployment choices.
- Piper was retained only as a fallback candidate. Its engine license is not enough: each voice package has separate provenance and sometimes non-commercial or unclear terms.
- A generic local TTS model is not a hosted recitation-trained clone. ElevenLabs is named to make the hosted interface testable, not to approve a vendor or authorize a person's voice.

### Adoption gates and uncertainty

Before adoption, record target-machine benchmarks, exact downloaded artifact digests, license/provenance review, deterministic smoke and critical-failure evals, and author comfort. Hosted voice additionally requires consent scope, retention/deletion behavior, revocation, disclosure, and a tested text fallback. Claude cross-review is requested; its outcome and August's adoption decision are not implied by this ADR.

### Sources

- [BGE-M3](https://huggingface.co/BAAI/bge-m3)
- [Qwen3-30B-A3B model card](https://huggingface.co/Qwen/Qwen3-30B-A3B)
- [Qwen3-30B-A3B-GGUF artifact](https://huggingface.co/Qwen/Qwen3-30B-A3B-GGUF/tree/e4f67a52d4bd1ea8fa6a5da13e415a9c177aa723)
- [ElevenLabs voice cloning](https://elevenlabs.io/docs/eleven-creative/voices/voice-cloning/) and [privacy policy](https://elevenlabs.io/privacy-policy)
- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)
