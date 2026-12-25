# One-time preparation contract

Dormant library only. No CLI, service, startup hook, grant or live permission.
Separate authorization is required for each production action. Use a trusted,
independently reviewed maintenance environment. Do not install these tools
inside the launch bundle. Keep the observer running. Fence submission routes
and exclude concurrent ledger maintenance or grant publication externally.

The owner prepares the root-controlled directory without a grant. The root
action create_lock creates the permanent lock exactly once. Verify its identity
and collector access independently. The collector action migrate requires the
existing private v1 ledger and permanent lock. It backs up the committed data,
checks both tables, adds the canonical canary table in a transaction and
returns the backup digest after reopening. Record the digest independently.
ready checks the resulting schema and unused slot without provisioning.
A structural pass says nothing about signer trust or external writer exclusion.

On any exception stop and inspect the original database, lock and backup.
An exception can occur after commit. Never retry blindly, remove the lock,
delete a consumed slot or restore an earlier database to rearm admission.
