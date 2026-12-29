# Vendored `bloodjs` (Blood 0.0.26 compatibility patch)

- Upstream: `https://github.com/bona-sh/bloodjs` (`v0.5.1`, commit `fe44a896875fef14e26b304c192d15215ce6f789`, MIT License)
- Included files: pure `.blood` library sources only (no `.js`/`.ts`/test artifacts).
- Patch applied for Blood `0.0.26`: `bench.blood:1699` `priv fn aot_row<S>` -> `priv fn aot_row<S: std.Storable>`.
- Remove this vendored copy and switch back to `source: .Git` once upstream `bona-sh/bloodjs` releases Blood `0.0.26` support.
