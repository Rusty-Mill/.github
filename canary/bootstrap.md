# Offline staging and isolated verification

The operator must independently authenticate the protected commit and tree,
the clean checkout, system Python and the bootstrap itself before use.
The manifest records bytes only. An untrusted checkout can produce a matching
manifest for malicious files. Never accept a manifest from the runtime bundle.

In isolated offline staging, call bootstrap.build with the verified full SHA,
absolute checkout Path and a new output Path in a private directory. Review
the generated SHA-256 manifest against the protected tree independently.
Discard incomplete staging. No installation is performed here.

A separately approved installation must make the revision directory under
/opt/dottius-canary and the matching JSON under /etc/dottius-canary/manifests
root-owned and immutable to the collector. Keep the reviewed bootstrap outside
the bundle. Run the trusted system Python with -ISB and the trusted bootstrap
file followed by the approved SHA, as the dedicated Hive account, in a fresh
process with a clean system import path. The process imports captured bytes
only after verification, checks the disabled flag and exits. No signer,
grant, enqueue or activation is provided. Future runtime files must also be
included in hive.FILES and independently reviewed.
