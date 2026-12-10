### Fixed
- A re-slice refused because the job's earlier sliced file is still being downloaded from the PC now says so («прошлый нарезанный файл этого задания ещё забирается с ПК, попробуй через минуту») instead of «слайсер на ПК занят другой нарезкой». slice-agent marks that 409 with `"what": "sliced_file"`; an older agent's 409 reads as before.
