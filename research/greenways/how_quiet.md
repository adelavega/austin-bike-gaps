# How quiet are Austin's local streets?

**Most have few enough cars. Few are slow enough. And the ones that go somewhere are busier.**

- **Traffic:** of 2,075 miles of local streets, about 68% carry under 500 cars a day (Vancouver's target). About 92% carry under 1,500 (what NACTO prefers).
- **Speed:** on about 65% of local miles, the fastest 15% of drivers top 25 mph. On about 24% they top 30.
- **Both:** only about a third of local miles have under 1,500 cars and stay within 25 mph.
- **Through streets:** 166 miles of local streets are at least half a mile long and touch two or more big streets. A third of those miles top 1,500 cars. About 60% top 30 mph.

So most greenway routes would need slowing, and about a third of the useful streets would need fewer cars or a parallel block.

At 1,500 cars a day, the busiest hour brings one car every 26 seconds. At 500, one every 80.

## The old rule was too kind

The network calls any 25-30 mph two-lane street calm. Of the 2,351 miles of small streets it calls calm today, 18% carry over 1,500 cars and 8% over 3,000. Do not use its `aadt` column on local streets: TxDOT enters the same number (195 or 204) on 82% of its local records.

## Streets that look quiet but are not

| Street | Estimate now, cars/day | City counts |
|---|---|---|
| Woodrow | 3,900 | 3,900-4,900 (2015) |
| Pecos | 3,500 | 4,600-4,900 (2015) |
| West Lynn | 3,200 | 2,300-6,000 (2015) |
| East Annie | 3,000 | 2,900 (2021) |
| Nueces | 2,800 | 2,800-6,400 (2015) |
| South 5th | 2,600 | 3,800-6,100 (2015) |
| Speedway near 34th | 2,600 | 2,600 (2021) |
| Bluff Bend | 2,350 | 2,050 (2021) |
| Morrow (a neighborhood bikeway today) | 1,850 | 1,700-2,400 (2015) |

About a quarter of the miles the City plans as neighborhood bikeways top 1,500.

Truly quiet, about 600 or less: Avenue G, Rosedale Avenue, East 47th, Woodlawn, Willow, Romeria, Wilshire.

## What goes with speed

Measured on 223 local streets. The City picked these for its speed program, so they likely run faster than normal: 81% topped 25 mph and 39% topped 30.

- **Width matters most.** On 28-foot streets, 15% topped 30 mph. On streets wider than 34 feet, 68% did. About a fifth of local miles are that wide.
- **Traffic and length.** Under 250 cars a day, none topped 30. Over 1,500, 70% did. No street under 1,000 feet long did.
- **Humps:** 1 of 11 streets with humps topped 30. That is too few to prove anything, and the City's list has no install dates.
- **Straightness and slope** showed little.

## How good are the numbers?

*Measured:* City speed studies at 284 places (May 2021 and 2023), and one-day counts at about 1,200 small-street spots (2010 and 2015).

*Modeled:* the rest. The main input is a yearly traffic estimate the City holds for every street in Travis County. Its maker is not named; it likely comes from vehicle location data. It runs about a third low, so I scaled it to the City's counts.

Tested on areas the model had not seen, against the 2021 and 2023 counts:

- The typical miss is 27%. Four in five streets are within a factor of 1.6.
- Of streets predicted under 1,000 cars, 2% (3 of 159) really had over 1,500.
- Of streets predicted under 1,500, 11% had more. None had over 3,000.
- It catches 74% of streets over 1,500.

Two more checks agree. The 2022 estimate, scaled without any 2023 data, missed the 2023 counts by 23%. And streets that are the only way in to 20-80 homes come out at about 8 cars per home per day, which is normal.

Speed estimates typically miss by 2 mph and explain half of the variation. Treat them as odds.

Weak spots:

- 7% of small-street miles have no City estimate. A simple car-routing model fills in, with a typical miss of 53% (`modeled_weak`).
- May 2021 traffic was about 10% below 2023.
- At 25 spots, old counts topped 2,000 but the estimate is under 1,500. Recount before choosing them. Arroyo Seco and Garden Villa are two.

## Slope

About 10% of small-street miles have a stretch of 6% or more, by the City's 2003 spot heights. I found no definition of the City's slope class. By those heights, classes 1 to 4 center on about 1%, 3%, 5% and 7%.

## What I could not get

- **Results of 832 finished City traffic counts, 2019-2026.** The list is public; the numbers are not. This is the best thing to ask the City for.
- Totals for 3,902 older City counts. Only the locations are public.
- Rush-hour turning counts at 1,279 corners are public PDFs. I did not read them.

Code: `src/atx_bike/greenways/quiet.py`. Targets: [NACTO](https://nacto.org/cities-for-cycling/design-guide/bicycle-boulevards/route-planning) and [Vancouver](https://vancouver.ca/files/cov/design-guidelines-for-all-ages-and-abilities-cycling-routes.pdf), read as search excerpts.
