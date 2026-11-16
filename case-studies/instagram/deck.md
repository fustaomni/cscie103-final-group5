# Instagram: from a 300 TB+ Spark pipeline to a ranking platform for recommended content

Harvard CSCI E-103 · Case Study 1 · Group 3 · November 2026

Every statement cites one of twelve numbered sources, listed once each in `claims.toml`, as [S01].
Each source belongs to Instagram alone; claims stated for Facebook, for both apps together or for
Meta as a whole are kept out, and the register records each with the reason.

## Use Case & Company Background

**One use case: ranking what each person cares about, at a scale where most of it is recommended.**

- Instagram passed 3 billion monthly active users in September 2025 [S08].
- In July 2022, a little more than 15 percent of the Instagram feed was recommended by AI from people, groups or accounts people do not follow, with a goal to more than double by the end of 2023 [S02].
- About 40 percent of all content seen across Instagram was AI-recommended in April 2023 [S03], and more than 50 percent for the first time in April 2024 [S05].
- **Sources:** client events, read as average watch time, likes per reach and sends per reach [S06], and ranking events, what was shown and how it was scored [S01].
- **Consumers:** the ranking models across sourcing, early-stage and late-stage ranking [S07], and the people who see the results.
- **Latency:** training data is built offline in batch [S01]; serving narrows the candidates for each request in stages [S04].
- **Business context:** in Q3 2026, Instagram's global time spent per user reached an all-time high, with strength in both Reels and Feed [S12].

## Present State

### 2017: Instagram's own account of its Spark pipelines [S01]

- Instagram's Apache Spark pipelines, at 300 TB+, join ranking events and client events into labeled training examples for its ranking models [S01].
- The talk's lessons: serialized (Thrift) logging; persisting stages to HDFS as temporary tables; Kryo serialization; Big-O and data structures; data skew; testing on sampled data [S01].
- One slide is dated 15 March 2016, with the line see the moments you care about first; it is part of this 2017 talk, not a separate event [S01].

### 2025: the same use case, at over 1000 models [S07]

- Over 1000 production models across sourcing (retrieval), early-stage ranking and late-stage ranking [S07].
- A model registry is the source of truth; launch time fell from days to hours, from a few launches to over 10 a week [S07].

## Vision & Goals of Expected State

**Relevant, fresh, original content, launched safely and measured continuously.**

- **Engagement, Q1 2026:** Instagram's ranking improvements drove a 10 percent lift in Reels time spent; the advances behind them include doubling the length of the user interaction sequences used for training, describing each interaction more richly, indexing new posts faster and better content understanding [S09].
- **Engagement, Q3 2026:** relevance launches raised Reels time spent over 4 percent, driven in part by a model architecture that ranks sequences of Reels at a time and by richer watch-time signals [S12]. Each lift is reported for its own quarter.
- **Freshness:** nearly 45 percent of recommended Instagram Reels are less than one day old, up more than 11 percentage points from Q2 2026 [S12].
- **Originality:** 75 percent of US recommendations come from original posts [S11]; accounts that mainly repost photos and carousels are no longer eligible for recommendation [S10].
- **Velocity and reliability:** launches from a few to over 10 a week, and a stability of 1 or 0 from calibration and normalized entropy, with SLOs [S07].

## Summarize the Tech/Business current & future states

| Current tech challenges | Current business ramifications |
| --- | --- |
| Instagram's Spark pipelines build its training data at 300 TB+ [S01] | More than 50 percent of what people see on Instagram is recommended [S05] |
| Over 1000 production models to launch and keep stable [S07] | The recommended share grew from a little more than 15 percent of the feed in 2022 [S02] |

| Future tech benefits | Future business outcomes |
| --- | --- |
| A registry, automated launches and stability SLOs [S07] | Over 10 launches a week, from a few [S07] |
| Longer, richer interaction sequences [S09]; Reels ranked as sequences [S12] | Reels time spent up 10 percent in Q1 2026 [S09] and over 4 percent in Q3 2026 [S12] |

## Proposed Architecture

```mermaid
flowchart LR
  subgraph SRC["Sources"]
    CE["Client events: watch time, likes, sends"]
    RE["Ranking events: shown and scored"]
  end
  subgraph STO["Logging and storage"]
    TL["Serialized Thrift logs"]
    HD["HDFS temporary tables"]
  end
  subgraph OFF["Offline processing and training"]
    SP["Spark ETL and Training Data Joiner"]
    TR["Training on longer interaction sequences"]
  end
  subgraph OPS["Model operations"]
    MR["Model registry, automated launch, stability SLO"]
  end
  subgraph SRV["Online serving"]
    RT["Sourcing: retrieval"] --> ES["Early-stage ranking"] --> LS["Late-stage ranking (heavier, MTML common)"]
  end
  CE --> TL
  RE --> TL
  TL --> HD --> SP --> TR --> MR --> RT
  LS --> FR["Final reranking (Explore)"] --> OUT["Feed, Stories, Reels, Explore"]
  OUT -. "interactions (likes, sends, shares in messages) become training data" .-> CE
```

| Block | Status | Evidence |
| --- | --- | --- |
| Client events: average watch time, likes per reach, sends per reach | verified | [S06] |
| Ranking events, serialized logging, HDFS, Spark and the Training Data Joiner | verified | [S01] |
| Training on doubled, richer interaction sequences | verified | [S09] |
| Model registry, automated launch, stability SLO | verified | [S07] |
| Retrieval, early-stage and late-stage ranking | verified | [S04] [S07] |
| Reels ranked as sequences, with richer watch-time signals | verified | [S12] |
| Freshness tracked as an SLO beside stability | proposed by Group 3 | metric from [S12] |
| Originality carried as a joined training signal | proposed by Group 3 | policy from [S10] [S11] |

## Implementation Details & Analysis

### How ETL and model training are done

- **ETL:** Spark joins ranking events with client events into labeled training data; stages persist to HDFS as temporary tables, with Kryo serialization and tests on sampled data [S01].
- **Models:** over 1000 production models across the funnel, each prediction judged by calibration and normalized entropy [S07].
- **Training data:** longer user interaction sequences, each interaction described more richly [S09].

### How the model fleet is operated and hardened

- **Infrastructure:** a model registry is the source of truth, and launches are automated [S07].
- **Hardening:** a stability SLO for every registered model turns degraded predictions into an alert [S07].
- **Trade-off:** a lightweight first-stage ranker over thousands of candidates, then heavier ranking over fewer [S04].

### What Instagram has said comes next

- Ranking Reels as sequences rather than one at a time, with richer watch-time signals [S12].
- Recommending only accounts whose photos and carousels are original, not reposted [S10].

## Summarize & Next Steps

The use case is unchanged since 2017: rank what each person cares about from the events their viewing generates [S01].
What changed is scale and source: more than 50 percent of what people see is now recommended [S05], by over 1000 models [S07].
The data platform answered with operations as well as compute: a registry, automated launches and stability SLOs [S07].

**Next steps, proposed by Group 3:**

- Track freshness as an SLO beside stability, from the share of recommended Reels less than one day old [S12].
- Join originality into the training data as a signal, matching the recommendation policy [S10] [S11].

## References

- [S01] Spark Summit, Lessons Learned Developing and Managing Massive (300TB+) Apache Spark Pipelines in Production, Brandon Carl, Instagram, 31 Oct 2017. https://www.slideshare.net/SparkSummit/lessons-learned-developing-and-managing-massive-300tb-apache-spark-pipelines-in-production-with-brandon-carl
- [S02] Meta, Q2 2022 earnings call transcript, 27 Jul 2022. https://s21.q4cdn.com/399680738/files/doc_financials/2022/q2/Meta-Q2-2022-Earnings-Call-Transcript.pdf
- [S03] Meta, Q1 2023 earnings call transcript, 26 Apr 2023. https://s21.q4cdn.com/399680738/files/doc_financials/2023/q1/META-Q1-2023-Earnings-Call-Transcript.pdf
- [S04] Engineering at Meta, Scaling the Instagram Explore recommendations system, 9 Aug 2023. https://engineering.fb.com/2023/08/09/ml-applications/scaling-instagram-explore-recommendations-system/
- [S05] Meta, Q1 2024 earnings call transcript, 24 Apr 2024. https://s21.q4cdn.com/399680738/files/doc_financials/2024/q1/META-Q1-2024-Earnings-Call-Transcript.pdf
- [S06] Social Media Today, Instagram Shares Algorithm Insights To Inform Strategy, 22 Jan 2025. https://www.socialmediatoday.com/news/instagram-shares-algorithm-insights-2025/738034/
- [S07] Engineering at Meta, Journey to 1000 models: Scaling Instagram's recommendation system, 21 May 2025. https://engineering.fb.com/2025/05/21/production-engineering/journey-to-1000-models-scaling-instagrams-recommendation-system/
- [S08] Neowin, Instagram joins the 3 billion monthly active club alongside Facebook and WhatsApp, 24 Sep 2025. https://www.neowin.net/news/instagram-joins-the-3-billion-monthly-active-club-alongside-facebook-and-whatsapp/
- [S09] Meta, Q1 2026 earnings call transcript, 29 Apr 2026. https://s21.q4cdn.com/399680738/files/doc_financials/2026/q1/META-Q1-2026-Earnings-Call-Transcript.pdf
- [S10] Engadget, Instagram's recommendation algorithm will penalize 'unoriginal' photo and carousel posts, 30 Apr 2026. https://www.engadget.com/2160560/instagrams-recommendation-algorithm-will-penalize-unoriginal-photo-and-carousel-posts/
- [S11] MediaPost, Instagram Algorithm Update Discourages Reposted Content, 1 May 2026. https://www.mediapost.com/publications/article/414773/instagram-algorithm-update-discourages-reposted-co.html
- [S12] Meta, Q3 2026 earnings call transcript, 21 Oct 2026. https://s21.q4cdn.com/399680738/files/content_files/META-Q3-2026-Earnings-Call-Transcript.pdf
- Claims left out, each with its reason and the URL that shows it, are kept in `claims.toml`.
