# Talent Market Brief: Data Analyst in Bangalore

## Summary
The talent market for this role shows moderate activity across multiple distinct employers in the area. Because the volume figures are lower bounds due to API page and volume caps, you should treat these findings with caution.

## Hiring outlook: Competitive
39 distinct employers are hiring for this profile (46 exact-title postings).

## Insights

| # | Finding | Confidence | Postings behind it |
|---|---|---|---|
| 1 | 46 unique relevant postings found (46 exact-title matches, 0 from broadened search), from 123 raw results. The jobs API reported 197 matches for the primary title query. | High | 46 |
| 2 | 34 of 46 postings with a posting date were published in the last 14 days. | High | 46 |
| 3 | 39 distinct employers; most active: Eurofins GSC IT DC (3), Smiths Detection (2), Target (2), Cisco (2), Euromonitor (2). The top 5 account for 24% of postings. | High | 46 |
| 4 | Postings by location: Bangalore, Karnataka (42); Richmond Town, Bangalore (1); Indiranagar, Bangalore (1); Ramakrishna Hegde Nagar, Bangalore (1); Koramangala, Bangalore (1). | High | 46 |
| 5 | Only 4 of 46 relevant postings disclose usable pay (9% disclosure; 0 predicted estimates excluded), so no salary band can be stated. | Low | 4 |
| 6 | Most requested skills (counted once per posting, from description snippets; ranked by the number of distinct employers naming them): SQL (3 of 46 postings, 7%, 2 employers); Power BI (2 of 46 postings, 4%, 1 employer); Azure (1 of 46 postings, 2%, 1 employer); Cloud Data Integration (1 of 46 postings, 2%, 1 employer); Cloud Data Quality (1 of 46 postings, 2%, 1 employer); DAX (1 of 46 postings, 2%, 1 employer). At least one skill was found in 10 of 46 postings. | Low | 10 |

### What each insight means

1. This volume indicates steady baseline demand for the role, though the true market size is larger because volume figures are lower bounds due to API page and volume caps.
2. A significant portion of the postings are fresh, meaning the client is entering an active hiring market with recent momentum.
3. The employer base is fragmented among 39 distinct employers with no single company dominating hiring.
4. The vast majority of postings are concentrated in Bangalore, Karnataka, so there is no need to narrow the search further.
5. Because only 4 postings disclose usable pay, pay data is too thin to provide a reliable salary band.
6. Skill mentions are sparse because snippets are truncated at about 500 characters, so the client should not rely solely on these snippets for skill requirements.

## Recommendations

- **Suggested job title:** Data Analyst
- **Salary band:** No band recommended: only 4 postings disclose usable pay.
- **Skills to lead with:** SQL, Power BI, Azure, Cloud Data Integration, Cloud Data Quality, DAX, Databricks, ERP
- Highlight SQL and Power BI in the job ad since they are among the most requested skills in the description snippets.
- Target candidates across Bangalore, Karnataka given that 42 of the postings are located there.
- Prepare competitive compensation without relying on market benchmarks because pay data is too thin.
- Ensure the job ad clearly outlines all key requirements early in the text since description snippets are truncated at about 500 characters.

## Run notes

- **Request:** Data Analyst jobs in Bangalore
- **Clarification:** none needed
- **Data source:** adzuna
- **Search terms:** Data Analyst, Data Analytics Specialist, Business Intelligence Analyst
- **API calls:** 4 | **Raw results:** 123 | **Unique postings analysed:** 46

**Assumptions**

- Searched for Data Analyst roles in Bangalore, India.
- Adzuna salary figures are assumed to be annual unless implausible for the currency.

**Limitations**

- The API reported 197 matches for 'Data Analyst', but only the first 100 were fetched (page and volume caps); 123 postings were fetched in total across 3 title queries, so volume figures are lower bounds.
- Skills are counted from description snippets truncated at about 500 characters; requirements stated later in a posting are not seen.
- Only 4 postings disclose usable pay (9% disclosure); no salary band is stated.
- The hiring outlook is a demand-side proxy; no candidate-supply data was available.

**Method**

- Confidence: High = 20+ supporting postings, Medium = 8-19, Low = fewer than 8. Skills are capped at Medium (snippets) and set to Low when fewer than half of the postings yield any skill. Results where broadened matches outnumber exact matches are capped at Low.
- Salary confidence: High = 30+ usable disclosed salaries, Medium = 15-29, Low = fewer; capped at Medium when under 25% of postings disclose pay. No band is stated with fewer than 5.
- Salary: per-posting midpoints; median and middle 50% use linear-interpolation percentiles. Predicted and missing salaries are excluded, never zero.
- Salary periods: Adzuna sends no period, so figures are assumed annual; a value is read as monthly (x12) or hourly (x2080) only when the annual reading is implausible for the currency and the conversion is plausible. A range is excluded when either end is implausible for the currency or the high end is more than 5x the low end.
- Skills: counted once per posting and listed by the number of distinct employers naming them (then by postings), so one employer's templated postings cannot dominate the ranking.
- Deduplication: same source id or canonical URL, or same title + employer + location + description snippet. Different snippets are kept as separate vacancies.
- Hiring outlook rule: under 8 exact-title postings = Hard to fill; 12+ distinct employers = Competitive; otherwise Favourable.
