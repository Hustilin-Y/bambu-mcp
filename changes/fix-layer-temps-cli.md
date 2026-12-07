### Fixed

- Temperature towers print at their section temperatures: the slice-agent passes the per-layer
  `M104` to Studio CLI as a `--load-custom-gcodes` JSON file. The CLI ignored the
  `custom_gcode_per_layer.xml` the agent wrote into the 3MF, so print 62 ran at one temperature.
