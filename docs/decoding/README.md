# Decoding and logical recovery

[Documentation](../README.md)

A correction can match a measured syndrome and still leave a logical
error. Even a lightest correction can belong to a less probable logical
class. Choose the guide that matches the question you need to answer.

| Question | Start here |
| --- | --- |
| How do I decode a syndrome or erasure? | [Reference decoders and sparse belief propagation](methods.md) |
| Can I search for a lighter correction under a node limit? | [Bounded syndrome branching](branch.md) |
| Can I certify the minimum correction weight? | [Binary minimum certificates](minimum/README.md) |
| Which logical class is most likely for a given noise model? | [Simplex–repetition examples](simplex/README.md) |

For a known physical error, check the residual after correction. The
[memory experiments](../experiments/memory/README.md) compare logical
success on shared errors. For optimization over all recovery channels
at small dimensions, see [fixed-encoding recovery](../foundations/channels/recovery.md).
