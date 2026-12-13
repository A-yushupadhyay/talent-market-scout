from app.tools import search_jobs


def check(role: str, location: str, country: str, pages: int = 2) -> None:
    posts, total = [], 0
    for page in range(1, pages + 1):
        r = search_jobs.invoke({"role": role, "location": location, "country": country,
                                "page": page, "results_per_page": 50})
        if not r["ok"]:
            print("  ERROR:", r["error_kind"], r["error"])
            break
        posts += r["postings"]
        total = r["total_available"]
        if r["returned"] < 50:
            break

    n = len(posts)
    if n == 0:
        print(f"{role} | {location}: no postings")
        return
    any_salary = [p for p in posts if p["salary_min"] or p["salary_max"]]
    predicted = [p for p in any_salary if p["salary_is_predicted"]]
    real = len(any_salary) - len(predicted)
    unique = {((p["company"] or "").lower(), (p["title"] or "").lower(), (p["location"] or "").lower())
              for p in posts}
    desc_lens = [len(p["description"]) for p in posts]
    print(f"{role} | {location} ({country})")
    print(f"  total_available={total} fetched={n} unique(company,title,location)={len(unique)}")
    print(f"  salary: any={len(any_salary)} predicted={len(predicted)} real={real} ({real / n:.0%} real)")
    print(f"  description length: avg={sum(desc_lens) // n} max={max(desc_lens)}")


if __name__ == "__main__":
    check("data analyst", "Bangalore", "in")
    check("python backend engineer", "Bangalore", "in")
    check("software engineer", "Texas", "us")