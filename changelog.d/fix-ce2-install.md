### Fixed
- install.sh now releases its lock and staging dir on SIGQUIT and SIGHUP (they leaked on SIGQUIT), names the real blocker when a takeover is in progress, and takes over a lock whose pid was reused by an unrelated process instead of refusing forever.
