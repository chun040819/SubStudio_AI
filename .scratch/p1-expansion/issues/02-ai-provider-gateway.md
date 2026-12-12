# 02: Configure AI providers and inspect capabilities

**What to build:** Choose providers by task and inspect verified, unsupported and unknown capabilities.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

**Spec and tests:** Q19–24 T5

- [ ] Default to Asr, Furen-std for Translation and Nkust for vision, semantics and planning. Keep keys server-side.
- [ ] Probe images, JSON and native tools independently with synthetic inputs. Never infer capability from a listing.
- [ ] Test unsupported modes and outages without silent failover or Project data disclosure.
