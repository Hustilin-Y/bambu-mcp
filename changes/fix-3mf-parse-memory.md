### Fixed
- A ready 3MF with big meshes no longer pushes the service to its memory limit: mesh members are parsed as a stream into compact arrays instead of whole XML trees and tuple lists (traced peak ~61 MB down to ~5 MB on a test file with 11 MB of mesh XML), and `ready_job_parts` reads the file once instead of twice.
- Cleaning a ready 3MF streams its members into the new zip instead of holding each one whole.
