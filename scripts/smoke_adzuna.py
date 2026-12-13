import json
from app.tools import search_jobs

res = search_jobs.invoke({"role": "data analyst", "location": "Bangalore", "country": "in",
                          "page": 1, "results_per_page": 5})
print("ok:", res["ok"], "| total_available:", res["total_available"], "| returned:", res["returned"],
      "| currency:", res["currency"], "| error:", res["error"])
for p in res["postings"][:3]:
    print(json.dumps({k: p[k] for k in ("title", "company", "location", "salary_min",
                                         "salary_max", "salary_is_predicted", "created", "url")}, indent=2))