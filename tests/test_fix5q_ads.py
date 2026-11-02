"""fix5q: the Meta CTA button matches the ad's ask; static briefs carry no 'first 3 seconds' / N/A fields."""
from operator_ai import mbang

AD = """### Ad 1 · Feed · 1:1

**Hook:** Still doing receipts at 11pm?

**Primary text:**

Snap photos of your receipts. We do the rest.

No more admin eating your evenings. Book a free call.

**Headline:** Learn more about it
**Description:** Done from photos of your receipts
**CTA button:** Learn More

**Creative brief:** format: static image; first 3 seconds: N/A; visual: a pile of receipts on a van dashboard

### Ad 2 · Reels · 9:16

**Hook:** Dad, desk job, no gym?

**Primary text:**

12 weeks. 3 check-ins a week. DM me or tap below.

**CTA button:** Learn More

**Creative brief:** format: video; first 3 seconds: dad lacing trainers in a hallway; visual: home workout clips; on screen text: N/A
"""

def test_align():
    out = mbang._align_ads(AD)
    assert "**CTA button:** Book Now" in out and "**CTA button:** Send Message" in out
    assert "N/A" not in out and "format: static image; visual: a pile" in out
    assert "first 3 seconds: dad lacing trainers" in out

def test_meta_cta():
    assert mbang.meta_cta("Independent owners. Message us to book a call.", "Book your call now") == "Send Message"
    assert mbang.meta_cta("Save your free seat for Thursday.", "Learn More") == "Sign Up"
    assert mbang.meta_cta("A calm first visit.", "Book your call now") == "Book Now"
    assert mbang.meta_cta("A calm first visit.", "Apply Now") == "Apply Now"
    assert mbang.meta_cta("Apply for a strategy call below.", "Learn More") == "Apply Now"

def test_single_edited_ad_block_aligned():
    from operator_ai import mbang
    blk = "**Hook:** You're the bottleneck.\n\n**Primary text:**\nWe map your delivery.\n\nBook a free call.\n\n**Headline:** Stop\n**CTA button:** Learn More\n\n**Creative brief:** format: static image; visual: desk; first 3 seconds: N/A"
    out = mbang._align_ads(blk)
    assert "**CTA button:** Book Now" in out and "first 3 seconds" not in out and "N/A" not in out
