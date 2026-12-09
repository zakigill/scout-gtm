# Scout business context

Read at the start of every session. Facts only; "TBC" means unknown or unconfirmed: never fill it with a guess.

## 1. What Scout is

* Network intelligence platform for VCs raising capital, built by ex-VCs and AI engineers.
* Maps the team's own network (LinkedIn, email, WhatsApp, calendar) over a pre-populated LP to VC to startup database and shows the warmest route into each LP, GP or founder. The win is the network layer, not the LP list.
* Features: constellation, trust paths (1st/2nd degree, via co-investors and portfolio founders), co-LPs, queryable search, LP reports, Soniq, boards, Data Hub, event guest mapping, Scout MCP for Claude. Covers HNWIs and angels too; clients can add LP data privately.
* Secondary uses seen in deals: acquirer mapping, portfolio support (Eight Roads), deal sourcing.
* Problem: network knowledge sits in personal silos and static LP lists don't show who can introduce you. 80% of 130+ VC funds disliked or avoided their CRM (scout-vc.app/report).
* Daily users: IR/fundraising owner, analysts, associates, chiefs of staff. Partners connect accounts and use it lightly.

## 2. ICP

* Firm type: VC funds, including emerging managers. Never drop large managers (e.g. Speedinvest, OMNES) for size.
* Fund stage: Fund II and above is ideal; Fund I and early raisers are slightly weaker but still in ICP. Funds currently in market score highest (announced first or second close is the strongest signal). Urgency comes once the raise process is set up, not when a fund first opens.
* Fund size: no exclusion, including when size is unknown.
* Geography: Western Europe is the best fit, Nordics included (all countries weighted equally). US funds are also being considered: treat as in scope but below Western Europe until confirmed.
* Sectors: no restriction (TBC whether any sector is preferred).
* Strong signals: raising and struggling but not cash-strapped; values its network; IR/fundraising staff or a new "capital raiser" hire; first external LPs.
* Weak or not a fit, and why:
  * "Overdue but not yet raising": no urgency.
  * Reached final close: remove from target list.
  * Advisory boutiques, banks, holdings, closed municipal/public funds, PE: not raising a VC fund from LPs.
* Universe: October 2026 PitchBook export plus Clay alerts. "# Funds Open = 1" means in market; "Most Likely Fundraising" is an unreliable hint.

## 3. Buyer personas

* Feels the pain: IR/fundraising lead, Head of IR, Investor Relations Principal, partner running the raise.
* Uses it daily: analysts, associates, senior associates, chiefs of staff, IR analysts. Never dismiss juniors by title: they are often the best champions.
* Signs: GPs, managing partners, founding partners (budget holders).
* Avoid: chairmen, board members, people not on the fund team, and data managers. Full list TBC.

## 4. Current customers (for name-drop matching)

Never hardcode the customer list: it changes as deals close. Every time:
* Pull it live from the Scout MCP: `scout_list_stack_cards(stack_type="CURRENT_CUSTOMERS")`, paging until no cursor comes back. All columns count except Churned.
* For matching a prospect to customers, use the `scout-customer-name-drop` skill rather than reasoning from scratch.
* Never cite: Extantia (did not pay), any card in Churned.
* Customer facts (fund number, vintage, stage, sector) come from public sources and are checked each time. Unknown means TBC, never a guess.
* Illuminate Financial, ETF Partners, Northzone and Unruly Capital are Francesca's relationships. They may be name-dropped in outreach (Zaki, 9 Dec 2026); check with Francesca before offering a reference call.

## 5. Value propositions and proof points

* IR/fundraising lead: warmest route into each target LP; co-LPs that move together; no LinkedIn desk research.
* Juniors: zero admin, queryable data, LP dossiers before meetings.
* GPs: the firm's network becomes a permanent asset; Soniq for deal sharing with peer GPs.
* Proof (from 2-pager): 10,000+ hours of research eliminated for partner funds; 1,000+ manually verified LPs with live 2026 mandates; 100,000+ relationship signals; 60% average enrichment of a client's LP database at onboarding.
* Database: c. 3,000 LPs (US 34%, Europe 53%, Asia 6%, RoW 7%), c. 40 added monthly. Share the regional split only if asked.
* Assets: country Public LP reports (Germany, Denmark, Italy, Finland, Iceland, Norway, Sweden), LP Analysis Reports, our 2-pager.
* Public customer outcomes: none confirmed. Say "they use Scout", never what for. Customer count: "about 30 deals in 8 months" (Zaki); confirm with Francesca.

## 6. Objections

* "We already know everyone": agree, then show the constellation plus co-LPs; close: "Worst case, you confirm you really do know everyone."
* "We use Affinity / built our own": "Affinity's great at who you know. Scout shows how to reach the LPs you don't know yet, through the GPs they've backed." For in-house builders, Scout is the clean relationship data under their stack.
* Price: "If it gets you one LP meeting you'd otherwise never get, it's paid for itself."
* Free trial or monthly plan: no monthly plans. Annual, payable in two instalments; full access from day one with a 30-day money-back guarantee.
* Data security: works like any other CRM. Security whitepaper exists; detailed questions go to Francesca.
* "Who else uses it?": name two lookalikes; offer a reference call only after checking with Francesca.
* Pricing: standard €3.5k/year single user, €10k/year up to six users. Smaller packages have been quoted (e.g. €2k / €5k); when to discount: TBC.

## 7. Competitors and alternatives

* Affinity: incumbent VC CRM. Never call it manual. Position on reaching unknown LPs.
* Attio, 4Degrees, Folk, Dynamo, DealCloud, Airtable, Notion, spreadsheets: empty boxes to fill; Scout comes pre-populated and network-first.
* PitchBook and static LP lists: a list doesn't show who can introduce you.
* LP Grid: LP data competitor; positioning TBC.
* Data Driven VC (LP list + CRM): similar team price, but connection data goes to Happenstance, a generalist network tool that doesn't know who is an LP.
* Don't state competitor facts you can't source.

## 8. Messaging rules

* Tone: concise, friendly, humble, human. Never read as AI-written. No hype for mission-driven people.
* Format: no em dashes; • bullets, never hyphens; blank line between paragraphs.
* Use: "network intelligence platform", "warmest route", "constellation", "our 2-pager".
* T1 (first LinkedIn message):
  * P1: hyper-personalised hook, best rung available: (1) recent or upcoming raise/calendar fact (close, anchor LP, event); (2) quote a line from their own post; (3) firm or portfolio news; (4) a natural fundraising question. Hooks older than about 3 months only if significant.
  * P2: "We're a team of ex-VCs and AI engineers who've built a network intelligence platform for VCs raising capital, used by [2 to 3 peers]."
  * P3: "I thought I could show you your warmest paths to an LP currently on your radar?" Variants Zaki uses: "I thought I could show you the warmest paths from your network into the LPs on your radar at some point?"; "I've prepared some LPs that should be on your radar, and we can look at who in your team has the warmest paths into them. Do you have 30 mins to see this?"
  * Only the first line changes much from person to person: it must be specific to them and must not read as AI-written. P2 and P3 stay close to the wording above.
  * Zaki's real T1s (8 Dec 2026):
    * "Morning Louis, shame I didn't catch you at IPEM. How was it this year?
      I wanted to get on your radar as we're a team of ex-VCs and AI engineers who've built a network intelligence platform for VCs raising capital, already used by Northzone, HCVC and others.
      I thought I could show you the warmest paths from your network into the LPs on your radar at some point?"
    * "Hi Alessandro, congrats on the first close and securing Lazio Innova.
      For context, Scout is a network intelligence tool built for emerging VCs that are fundraising. It layers your personal or fund-specific network over a database of LPs, GPs, and portcos.
      I've prepared some LPs that should be on your radar, and we can look at who in your team has the warmest paths into them. Do you have 30 mins to see this?"
    * "Hey Juan, I was exploring Adara's portfolio companies on the new website, looks great!
      For context, we've built a network intelligence tool for VCs, recently partnering with HCVC, Northzone, and others, which layers your team's collective network over a database of LPs, GPs and portcos.
      Do you have 30 mins next week? I can show you how to map Adara's warmest path into a specific LP or co-investor."
    * "Hi Sointu, I just read your post on VC being an attention game. While building Scout we've come to see that a warm intro from a mutual connection is what gets you in a room with an LP faster than any post."
  * Fund events as hooks: a fund launch, a first or second close, or a new fund vehicle (from the Signals tab). Never congratulate a final close as if the raise is still on.
* T2 (follow-up, fixed): "Hi {first name}, if there's a GP or LP you're keen to build a relationship with, send me the name. I'll run it through Scout and show you your warmest route in (takes me 5 mins)."
* T3 (last follow-up, fixed): "Understand you're busy, here's a 2-pager on us." (attach the 2-pager PDF).
* Name-drops: 2 to 3 live customers matched on profile (stage, fund maturity, geography, sector; section 4 and the matching principles in the `scout-customer-name-drop` skill). No connection checks for routine T1s (decided 9 Dec 2026).
* Never: assume a fund is raising; claim Zaki attended or met anyone; invent use cases or stats (no EIF/KfW "60%", no "50% of LP info isn't public"); mention Socious or Extantia; use deaths, politics, legal trouble or failures as hooks.

## 9. Team

* Francesca Baillieu: founder. Runs demos and events (Public LP Database launches), owns key relationships (above, plus Italy event VIPs). Nordic event outreach is sent from her account.
* Zaki Gill: Director. Prospecting, LinkedIn outreach, Clay/GTM engineering, demo follow-ups, LP reports, customer MCP setup sessions, building toward running demos himself.
* Handoff to Francesca: any contact she owns, reference-call requests, security questions. Formal handoff criteria for new leads: TBC.

## 10. Glossary

* T1: first LinkedIn message in a sequence (not tier 1).
* Constellation: visual map of a user's network. Soniq: VC to VC deal sharing and intros.
* Stack/board: Scout pipeline board (customer columns: Full Scout Platform, Sourced, Churned). Data Hub: where entities are added and edited.
* Co-LPs: LPs in the same funds as a given LP. Warm path: route to a target via your network.
* Emerging manager: raising Fund I or II (Francesca); Zaki's working version: fewer than 3 funds closed.
* First/final close: first commitments banked / raise finished. Anchor LP: first large LP.
* Vintage: fund start year. Dry powder: uncommitted capital. Evergreen/semi-liquid: open-ended fund.
* SEIS/EIS: UK tax-relief schemes; such funds raise from angels and HNWIs (high-net-worth individuals).
* IR: investor relations. MCP: connector letting Claude query Scout.
