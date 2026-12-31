/* The words for each street: what we would do, each option in a sentence or two, and what to know first. */
window.STREETS = [
  {
    key: "grover", n: "Grover", h: "Grover needs no diverters",
    p: ["This route runs 3.1 miles from US 183 to North Loop by Kromer, Tisdale and Grover. Speed cushions are enough for everything north of Romeria. South of there, drivers use Grover and Houston Street to reach North Lamar.",
      "Grover is 38 feet wide on that stretch, so we would give bikes their own two-way lane down to North Loop and skip Houston Street. It would meet the two-way lane from North Loop to 49th that the City lists as finished in February 2026."],
    today: "The route as our first report drew it, ending on Houston Street at North Lamar.",
    o: {
      calm: { t: "Cushions only", d: "Cushions and 20 mph signs from US 183 to North Lamar, and a one-block bike lane on Morrow.", v: "Half a mile stays too busy by 2015 counts, mostly on Houston Street. By the 2023 estimates, no block does." },
      lane: { t: "Cushions and a lane", d: "Cushions from US 183 to Romeria, then a two-way protected lane on Grover from Romeria to North Loop. A one-block lane on Morrow links Tisdale to Grover.", v: "Every shared block is under the limit in both sets of numbers, and no turn is closed. Parking comes off at least one side of Grover for 0.7 miles." },
      closure: { t: "Three diverters", d: "Full filters on Grover between Pasadena and Richcreek, and on Houston Street by McCallum High. No driving north into Grover from Houston.", v: "Under the limit too, but Woodrow gains 1,300 cars a day and North Loop 1,900. Nearly a mile of small streets goes over 1,000." },
    },
    know: ["The City already lists a two-way protected lane on Grover as a possible project, with no date.", "A push-button beacon at West Anderson and Tisdale is a third of the cost.", "McCallum High is beside the route. School mornings will be busier than these daily numbers suggest.", "Gault Street, a small street next to Grover, would go from about 840 to 1,210 cars a day.", "Since 2021 there have been 65 crashes along the route, corners with big streets included. 43 people were hurt and none killed."],
  },
  {
    key: "clawson", n: "Clawson", h: "Clawson needs the most, and could reach Stassney",
    p: ["We carried this route south down Vinson and Emerald Forest, so it now runs 4.3 miles from Collier Street to Stassney Lane. More than half is already built: protected lanes on Bluebonnet, Southridge, part of Banister and Emerald Forest, and most of a path on Vinson.",
      "The gaps are the shared streets between them, and 1,300 feet of path on St. Elmo and Vinson. The busiest shared streets, Del Curto and Casey, carry 2,100 to 3,200 cars a day by 2015 counts. That is too many for cushions alone."],
    today: "The route today, carried on to Stassney. Where the edge is solid green, bikes already have a lane or path.",
    o: {
      calm: { t: "Cushions only", d: "Cushions and 20 mph signs on 1.4 miles, protected lanes on Banister from Ben White to Casey, and the missing path on St. Elmo and Vinson.", v: "The easiest to accept. 0.7 miles stays too busy by 2015 counts, on Del Curto, Clawson and Casey." },
      two: { t: "Two half closures", d: "Everything in the first option, plus a two-way protected lane on Del Curto from Bluebonnet to Cinnamon Path. No driving north into Clawson from Valleyridge, or into Mount Vernon from St. Elmo.", v: "Casey and Mount Vernon end up right at the limit, and the rest is under it. Redd Street gains about 480 cars a day by 2015 counts." },
      shift: { t: "Move to Kinney", d: "No closures. After the Del Curto lane, the route turns off to Cinnamon Path, Kinney, South Oak and Dolphin. All of them carry under 800 cars a day now.", v: "Much calmer and a little flatter, with nothing to argue about. But it adds turns and 400 feet, our bike model gives it 15% to 27% less benefit, and Casey stays too busy by 2015 counts." },
      closure: { t: "Closures, no lane", d: "Cushions, the Banister lanes and the path. In place of the Del Curto lane, no driving south into Del Curto at Village Oak, or north into Mount Vernon from St. Elmo.", v: "Every shared block is under the limit, but small streets pay for it. Thornton gains 800 cars a day and Waterloo Trail 670." },
    },
    know: ["This pick only just works. When we changed how drivers choose their routes, up to 0.9 miles went back over 2,000.", "For about 400 feet Del Curto is only 28 feet wide. An 8-foot bike lane there leaves two narrow car lanes and no parking.", "The City plans protected lanes on Banister from Ben White to Casey, but hasn’t built them.", "The missing path is $1.1 million, almost two-thirds of the cost.", "Parts are steep. The worst 300 feet climbs at 10%.", "Since 2021 there have been 102 crashes along the route, corners with big streets included. 56 people were hurt, one of them seriously while biking. None were killed."],
  },
  {
    key: "wilson", n: "Wilson", h: "Wilson is mostly quiet already",
    p: ["This route runs 2 miles from South Lamar to South Congress by Evergreen, West Mary, Bouldin, Live Oak and Wilson. South of Live Oak it carries under 750 cars a day.",
      "Only two blocks are too busy to share: Evergreen, and Live Oak between South 1st and Wilson. Cushions could be enough if traffic is as low as the 2023 estimates say. If not, two half closures finish the job."],
    today: "The route today. West Mary has painted bike lanes. Everything else is shared.",
    o: {
      calm: { t: "Cushions only", d: "Cushions and 20 mph signs, with push-button beacons at South Lamar and at West Oltorf.", v: "Those two blocks stay too busy by 2015 counts. By the 2023 estimates, none do. A good first step." },
      two: { t: "Two half closures", d: "The same, plus no driving north into Evergreen from West Mary, and no driving west into Live Oak from Wilson.", v: "No shared block tops 1,150 cars a day. South 5th and Dawson each gain about 570 by 2015 counts." },
      closure: { t: "Two full filters", d: "The same, with a full filter on each block in place of the half closures.", v: "Calmer still for the same money, but nobody could drive through either block. South 5th and Dawson gain about 850 each." },
    },
    know: ["West Mary is the weak link. Its lanes are only painted, and it carries up to 7,300 cars a day by 2015 counts. Above 3,000, NACTO calls for a buffer or a curb. None of these options fixes that. The City lists protected lanes there as a possible project.", "The two beacons are $1.2 million of the cost. The City has turned down a full signal at Oltorf and Wilson, and may refuse a beacon too. It has designed a signal at South Lamar and Collier but not started it.", "Our South 5th plan pushes cars off some of the same streets. If both go ahead, test them together.", "Since 2021 there have been 54 crashes along the route, corners with big streets included. 36 people were hurt, one of them seriously while biking. None were killed."],
  },
  {
    key: "woodhue", n: "Woodhue", h: "Woodhue has two good answers",
    p: ["Woodhue Drive runs 0.7 miles from Speer Lane to Matthews Lane, across William Cannon. By 2015 counts all of it is too busy to share, at 2,400 to 3,200 cars a day.",
      "Cushions plus one half closure bring it just under the limit. But the street is 40 feet wide, so a protected lane also fits. It costs more and takes parking, but it works however many cars there are."],
    today: "Woodhue today. It has no bike lane.",
    o: {
      calm: { t: "Cushions only", d: "Cushions and 20 mph signs from Speer to Matthews.", v: "0.3 miles stays too busy by 2015 counts, but by fewer than 200 cars a day." },
      one: { t: "One half closure", d: "Cushions, and no driving past Ivory Key Court toward William Cannon.", v: "Just under the limit on every block. Matthews gains 670 cars a day and Cooper 460 by 2015 counts." },
      closure: { t: "Two half closures", d: "The same, plus no driving south past Armadillo Road toward William Cannon.", v: "No block tops 1,250. But Emerald Forest gains 1,300 cars a day, and Armadillo, a small street, goes from 300 to 840." },
      lane: { t: "Protected lane", d: "No cushions and no closures. A two-way protected lane the whole way, which takes parking off at least one side.", v: "Moves no traffic and works at any volume. It costs two and a half times as much as our pick." },
    },
    know: ["The pick is fragile. The busiest block is only about 20 cars under the limit, and in our tests up to 0.4 miles went back over. If neighbors would rather give up parking than a turn, choose the lane.", "The City lists Woodhue as a possible neighborhood bikeway, with no date.", "Since 2021 there have been 34 crashes along the route, corners with big streets included. 28 people were hurt and none killed."],
  },
  {
    key: "lunar", n: "Lunar", h: "Lunar may only need cushions",
    p: ["This route runs 1.8 miles from South Congress to West Dittmar by Ainsworth, Merriwood, Sunstrip and Lunar. North of William Cannon it is calm enough to share today.",
      "Lunar Drive, south of William Cannon, is the question. It carries 2,100 to 3,200 cars a day by 2015 counts, but at most 1,750 by the 2023 estimates. Cushions bring nearly all of it under the limit either way."],
    today: "The route today. None of it has a bike lane.",
    o: {
      calm: { t: "Cushions only", d: "Cushions and 20 mph signs from South Congress to West Dittmar.", v: "About 500 feet stays too busy by 2015 counts, and nothing by the 2023 estimates. Start here." },
      one: { t: "One half closure", d: "Cushions, and no driving north on Lunar past Wishing Well Drive.", v: "No block tops 1,650. West Dittmar, a bigger street, gains 570 cars a day and Meadow Lea 270 by 2015 counts." },
      closure: { t: "One full filter", d: "Cushions, and a full filter on Lunar between Cloudview and Wishing Well.", v: "No block tops 1,250, for the same money. But nobody could drive Lunar from end to end." },
      lane: { t: "Protected lane", d: "A two-way protected lane on Lunar, and cushions on the rest.", v: "No closures, and it works at any volume. It costs nearly twice as much and takes parking on Lunar." },
    },
    know: ["This is one of the sturdier picks. It stayed under the limit in four of five tests of how drivers choose routes. In the fifth, 0.4 miles went over.", "The City lists painted bike lanes on Merriwood and Lunar as a possible project. NACTO accepts paint alone only up to 3,000 cars a day, close to what Lunar carried in 2015.", "Since 2021 there have been 33 crashes along the route, corners with big streets included. 22 people were hurt and none killed."],
  },
];
