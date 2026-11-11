"""Competitor-modelled funnel engine (master prompt Appendix F). Research layer first:
  records.AdRecord          one ad from any provider, same shape everywhere
  providers.meta_api        Route A: Meta Ad Library official ads_archive API (platform token)
  providers.member_links    Route B: links the member pastes (Ad Library ids, page ids, landing URLs)
  providers.foreplay        Route C: optional licensed provider, only behind spend approval and a monthly budget
  providers.house           Route D: the house reference library (R-001 = MBang's webinar funnel, structure only)
  discovery.discover()      runs the providers that are available and says plainly which were used
  ranking.rank()            groups ads by landing page and ranks the longest-running, most-backed funnels
No headless scraping of facebook.com/ads/library (ad_research keeps it behind OPERATOR_ADLIB_WEB_SCRAPE, default off)."""
