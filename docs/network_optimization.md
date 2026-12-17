# Ground station network optimization

`optimize_ground_station_network(network, policy)` selects one ground station
for a single satellite payload. It returns the station at each UTC sample,
scheduled intervals and bits, overlap intervals, best alternatives at eligible
handover decision points, actual switches,
and the usable time and bits for each eligible station if operated alone.
`optimize_links(timestamps_utc, links, policy)` accepts aligned station reports
under arbitrary link IDs, including satellite/station pairs.

The scheduler examines each simulation sample and each interpolated contact
boundary. Only stations with an active usable window are ranked. Select the
largest link margin, elevation or configured usable payload rate, or the
shortest slant range. Link margin is the worst required direction and uses the
payload modem's gross rate for its direction. Metrics are interpolated within
each sample pair. Ties favor the current station, then input order.

A voluntary switch requires the incumbent to have been operational for
`minimum_dwell`. Loss of the incumbent can force a switch. A direct switch
incurs `handover_delay` with zero transfer. The first acquisition and acquisition
after an idle period do not incur this delay. A switch already underway can be
redirected if its target becomes unavailable. Decisions use sampled estimates and
are greedy. Shorter sampling can improve switch timing.

Potential availability is the union of all usable windows. Scheduled availability
counts only active time after handover delays. Transfer integrates each selected
station's linearly interpolated payload rate over its scheduled time, in bits.
Contact and transfer gains compare with the best single station for each metric
and can be negative when the policy incurs switching losses.
