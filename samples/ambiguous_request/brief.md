# Talent Market Brief: Software Engineer in Texas

## Summary
The market for Software Engineer in Texas shows active hiring demand among 31 distinct employers with 98 unique relevant postings found. Volume figures represent lower bounds because the API reported 4092 matches for 'Software Engineer', but only the first 50 were fetched.

## Hiring outlook: Competitive
31 distinct employers are hiring for this profile (98 exact-title postings).

## Insights

| # | Finding | Confidence | Postings behind it |
|---|---|---|---|
| 1 | 98 unique relevant postings found (98 exact-title matches, 0 from broadened search), from 150 raw results. The jobs API reported 4092 matches for the primary title query. | High | 98 |
| 2 | 66 of 98 postings with a posting date were published in the last 14 days. | High | 98 |
| 3 | 31 distinct employers; most active: DataAnnotation (30), ATTAINX (10), Housecall Pro (6), Judge Group, Inc. (5), Revature (5). The top 5 account for 57% of postings. | High | 98 |
| 4 | Postings by location: Bee Cave, Travis County (10); Security Services, Bexar County (10); Trammells, Harris County (7); Austin, Travis County (6); Plano, Collin County (6). | High | 98 |
| 5 | Disclosed annual pay (USD): middle 50% 164,375 to 174,500, median 170,000, range 63,300 to 299,000, from 20 postings. 20% of relevant postings disclose pay; 78 predicted estimates were excluded. | Medium | 20 |
| 6 | Most requested skills (counted once per posting, from description snippets; ranked by the number of distinct employers naming them): C++ (5 of 98 postings, 5%, 4 employers); Linux (4 of 98 postings, 4%, 4 employers); Java (4 of 98 postings, 4%, 3 employers); C (3 of 98 postings, 3%, 3 employers); TypeScript (3 of 98 postings, 3%, 2 employers); Data Visualization (2 of 98 postings, 2%, 2 employers). At least one skill was found in 58 of 98 postings. | Medium | 58 |

### What each insight means

1. Volume figures are lower bounds because the API reported 4092 matches for 'Software Engineer', but only the first 50 were fetched.
2. A high proportion of recent postings indicates active and immediate hiring needs in the market.
3. Hiring activity is concentrated among a few dominant employers, meaning market dynamics are heavily influenced by high-volume posters like DataAnnotation.
4. Demand is spread across multiple areas rather than concentrated in a single hub.
5. This data reflects only the minority of postings that disclose pay.
6. These core technical skills appear in a limited number of postings, suggesting that ads do not heavily rely on standardized skill lists in description snippets.

## Recommendations

- **Suggested job title:** Software Engineer
- **Salary band:** USD 164,375 - 174,500 per year (middle 50%; median 170,000), from 20 postings that disclose pay
- **Skills to lead with:** C++, Linux, Java, C, TypeScript, Data Visualization, Git, Machine Learning
- Highlight competitive compensation starting around the middle 50% range of 164,375 to 174,500 USD to attract qualified talent based on the 20 postings that disclose pay.
- Target candidates proficient in top requested skills like C++, Linux, and Java.
- Broaden recruitment efforts across multiple areas such as Bee Cave, Security Services, Trammells, Austin, and Plano rather than focusing on a single city.

## Run notes

- **Request:** Engineer jobs in Texas
- **Clarification:** What specific type of engineering role are you looking for (e.g., Software, Civil, Mechanical)? -> Software
- **Data source:** adzuna
- **Search terms:** Software Engineer, Software Developer, Software Programmer
- **API calls:** 3 | **Raw results:** 150 | **Unique postings analysed:** 98

**Assumptions**

- Interpreted 'Engineer' as 'Software Engineer' based on user clarification.
- Adzuna salary figures are assumed to be annual unless implausible for the currency.

**Limitations**

- The API reported 4092 matches for 'Software Engineer', but only the first 50 were fetched (page and volume caps); 150 postings were fetched in total across 3 title queries, so volume figures are lower bounds.
- DataAnnotation accounts for 30 of 98 postings (31%); its templated postings may skew skill, location and pay figures.
- Skills are counted from description snippets truncated at about 500 characters; requirements stated later in a posting are not seen.
- 78 postings carried Adzuna-estimated (predicted) salaries; these were excluded.
- The hiring outlook is a demand-side proxy; no candidate-supply data was available.

**Method**

- Confidence: High = 20+ supporting postings, Medium = 8-19, Low = fewer than 8. Skills are capped at Medium (snippets) and set to Low when fewer than half of the postings yield any skill. Results where broadened matches outnumber exact matches are capped at Low.
- Salary confidence: High = 30+ usable disclosed salaries, Medium = 15-29, Low = fewer; capped at Medium when under 25% of postings disclose pay. No band is stated with fewer than 5.
- Salary: per-posting midpoints; median and middle 50% use linear-interpolation percentiles. Predicted and missing salaries are excluded, never zero.
- Salary periods: Adzuna sends no period, so figures are assumed annual; a value is read as monthly (x12) or hourly (x2080) only when the annual reading is implausible for the currency and the conversion is plausible. A range is excluded when either end is implausible for the currency or the high end is more than 5x the low end.
- Skills: counted once per posting and listed by the number of distinct employers naming them (then by postings), so one employer's templated postings cannot dominate the ranking.
- Deduplication: same source id or canonical URL, or same title + employer + location + description snippet. Different snippets are kept as separate vacancies.
- Hiring outlook rule: under 8 exact-title postings = Hard to fill; 12+ distinct employers = Competitive; otherwise Favourable.
