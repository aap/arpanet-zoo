# Examples: two machines, two segments

The descriptions the two-machine tests of Nov 2026 ran with (vishnu
192.168.0.3, the control; soma 192.168.0.14, Fedora); doc/design.md explains
them, README.md ("Several machines, other people's segments") says what to
type.

* `two-machines.json` (mode A): an overlay on network.json — IMP 2 and SRI-AI
  run on soma, everything else on vishnu, one control.
  `ARPA_NETWORK=network.json:network.local.json:examples/two-machines.json arpa up all`
* `segment-vishnu.json` (mode B, vishnu's side): an overlay that makes IMP 2
  and SRI-AI somebody else's (placeholders) and imports soma's export from
  `soma.json` next to it (`arpa export` on soma made it).
* `segment-soma.json` (mode B, soma's side): a description of its own — IMP 2,
  SRI-AI, the two joining lines, vishnu's IMPs as placeholders, vishnu's export
  imported from `vishnu.json` next to it.

The exports themselves are not here: each side makes its own with
`arpa export` and gives it to the other.
