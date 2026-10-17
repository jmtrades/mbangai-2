# New hard rule (13:48): the ONLY $ figure in a line is the amount we're adding.
# Shape: '[verified leak], and fixing it through your <lever> adds $X a month to <Brand>.'
# Each entry: brand_in_copy, lever, figure, [(leak phrase, specificity, credibility, voice)]
L = {
"Craig Proctor Coaching": ("Quantum Leap","webinars","$55k",[
 ("14 of your 15 free webinars play on Facebook with no opt-in",5,5,5),
 ("Only one of your 15 free webinars captures an email",5,5,5),
 ("Your free-webinars page sends 14 of 15 viewers to Facebook without taking a name",5,5,4),
 ("Your free-webinars page has no form and 14 Facebook links",4,5,4),
 ("Agents watch 14 of your free webinars without ever opting in",5,5,4)]),
"Elite CEOs": ("Elite CEOs","ads","$80k",[
 ("Your homepage splits founders across seven different next steps",5,5,5),
 ("Seven calls to action compete on your homepage",5,5,5),
 ("Founders land on seven separate asks on your homepage",4,5,4),
 ("Your homepage offers seven doors and no single path",4,5,5),
 ("Your old Elite Mastermind link now drops visitors on a seven-option homepage",5,5,4)]),
"Wealthy Investor": ("Wealthy Investor","ads","$90k",[
 ("The Wealthy Investor ad page has zero live ads",5,5,5),
 ("None of the roughly 28 live Meta ads under your name point at the coaching",5,5,4),
 ("Your live ads push the podcast, agency and mastermind but not the coaching",5,5,4),
 ("Wealthy Investor coaching has no paid traffic running today",4,5,5),
 ("Every live Meta ad under your name skips the coaching offer",4,5,4)]),
"The Strait Path": ("The Strait Path","webinars","$85k",[
 ("Your training page still sells an April 29th 2025 workshop",5,5,5),
 ("Your live-training RSVP page is still titled Strategy For 2025",5,5,4),
 ("An April 2025 workshop page is still taking RSVPs in October 2026",5,5,4),
 ("Visitors to your training page get a workshop date 18 months gone",4,5,4),
 ("Your RSVP page still pitches 2025 in late 2026",4,5,4)]),
"AdOutreach": ("AdOutreach","webinars","$50k",[
 ("Your webinar page still headlines New 2022 Edition",5,5,5),
 ("Your YouTube ads webinar is billed as the 2022 edition",5,5,4),
 ("Registrants see a 2022 headline on your 2026 webinar",5,5,4),
 ("Your sign-up page calls a four-year-old webinar new",4,5,5),
 ("The first thing your webinar page says is 2022",4,5,4)]),
"Warrior Program": ("the Warrior Program","ads","$60k",[
 ("Your homepage makes phones download 7MB across 241 requests",5,4,4),
 ("Your homepage loads 58 external scripts before anyone can apply",5,4,4),
 ("Mobile visitors pull 7MB before they reach Apply For Mentorship",5,4,5),
 ("Your homepage weighs 7MB on mobile",4,4,5),
 ("Every mentorship application starts on a 7MB homepage",4,4,5)]),
"10X Business Coach": ("10X Business Coach","webinars","$100k",[
 ("Your licensing call page still says register today for October 6",5,5,4),
 ("Your sign-up page is still selling an October 6 call that ended 11 days ago",5,5,5),
 ("Two of your webinar pages still sell August 25 and October 6",5,5,4),
 ("Your registration page is still taking seats for October 6",5,5,5),
 ("People are still registering for an October 6 call that already happened",4,5,4)]),
"SubTo": ("SubTo","ads","$75k",[
 ("Your newest live Meta ad dates from June 25",5,5,5),
 ("All 37 of your live Meta ads are over 90 days old",5,5,5),
 ("Your oldest live ad has been running for 904 days",5,5,4),
 ("None of your 37 live ads started after June 25",5,5,4),
 ("Your live ads are still running April 2024 creative",4,5,5)]),
"Ferry International": ("Ferry International","ads","$65k",[
 ("Your entry coaching plan still says Coming Soon",5,5,5),
 ("The first plan on your coaching page reads Coming Soon",5,5,4),
 ("Agents who want to start small hit Coming Soon on your plans page",4,5,4),
 ("Your plans page lists an entry tier nobody can join",4,5,4),
 ("Your plans page shows Get Started under a plan marked Coming Soon",5,5,4)]),
}
def variants(b):
    brand,lever,fig,leaks=L[b]
    out=[]
    for leak,s,c,v in leaks:
        for k,end in enumerate([f", and fixing it through your {lever} adds {fig} a month to {brand}.",
                                f", and fixing that through {brand}'s {lever} adds {fig} a month."]):
            t=leak+end
            if brand.startswith('the '): t=t.replace(f"through {brand}'s", f"through {brand}'s")
            n=len(t.split()); bv=5 if n<20 else 4 if n<=22 else 3 if n<=25 else 2
            vv=v if k==0 else max(v-1,1)  # the possessive form reads slightly clunkier
            out.append((s+c+5+bv+vv,t,(s,c,5,bv,vv)))
    return sorted(out,key=lambda x:-x[0])
