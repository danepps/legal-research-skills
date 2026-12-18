"""The Bluebook-table checks in citeform (added 2026-12-18): bluebook_tables.json
(T6, T7, T8, T9, T10.1, T11, T12, T13, T14, T16 of the 22nd edition) and
bluebook_t1_codes.json (T1's code forms), court-and-date parentheticals
(R. 10.4), case names (R. 10.2), months (T12), periodical abbreviations
(R. 6.1(a), R. 16), statutes and rules (R. 12, T1), constitutions (R. 11), pages,
notes and sections (R. 3.2, R. 3.3, T16), history phrases (T8) and judges in
parentheticals (R. 9, T11). The test citations are our own: real authorities
where the case matters, placeholder parties (Doe v. Roe) where only the form
does. bluebook_model_citations.json holds verified model citations that every
check must pass. Where the private data files are installed (the Bluebook's
own examples and Quick Style Guide), they are run too.

Run: python3 test_citeform_bluebook_tables.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citeform as c  # noqa: E402

FAILS = []
L = {"where": "footnote", "note": 1}


def check(cond, msg):
    print(("ok    " if cond else "FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


# ---- the tables -----------------------------------------------------------------
t = c.bluebook_tables()
check(t["edition"] == "22nd", "tables are the 22nd edition's")
check(len(t["T6"]["rows"]) == 307, "T6 has its 307 rows")
check(len(t["T7"]["rows"]) == 113, "T7 has its 113 rows")
geo = t["T10.1"]
check(len(geo["states"]) + len(geo["cities"]) + len(geo["territories"]) == 75, "T10.1 has its 75 rows")
check(len(t["T12"]["rows"]) == 12, "T12 has twelve months")
check(len(t["T13"]["rows"]) == 72, "T13 has its 72 rows")
check(c.expand_row("Administrat[or, rix]", "Adm’[r, x]")[1:] ==
      [("Administrator", "Adm’r", ""), ("Administratrix", "Adm’x", "")],
      "paired brackets expand in step")
check(("African", "Afr.", "") in c.expand_row("Africa[n]", "Afr."), "one-option bracket adds the long form")
check([w for w, _, _ in c.expand_row("Review, Revista", "Rev.")] == ["Review", "Revista"],
      "comma alternatives in T6 are two words")
check(c.expand_row("Law (first word)", "Law") == [("Law", "Law", "first word")], "row note is kept")
check(("Year Book", "Y.B.", "") in c.expand_row("Yearbook (or Year Book)", "Y.B."), "'or' note is an alternative")
m = c._maps()
check(m["t6"]["employee"] == "Emp." and c._word_abbr("Employees", m["t6"]) == "Emps.",
      "T6 'Employ[ee, er, ment]' expands, and the plural adds s ('Emps.', T6's own example)")
check(c._word_abbr("Associations", m["t6"]) == "Ass’ns", "plural adds s inside the apostrophe form")
check(m["t10"]["new york"] == "N.Y.", "New York is the state in T10 lookups")
check(m["months"]["september"] == "Sep.", "T12 (22nd ed.) gives Sep.")

# ---- periodicals ----------------------------------------------------------------
for title, want in [
        ("Harvard Law Review", "Harv. L. Rev."),
        ("Yale Law Journal", "Yale L.J."),
        ("Georgetown Law Journal", "Geo. L.J."),                  # R. 6.1(a) spacing
        ("Boston College Law Review", "B.C. L. Rev."),           # R. 6.1(a) spacing
        ("New York University Law Review", "N.Y.U. L. Rev."),    # R. 6.1(a) spacing
        ("Southern Illinois University Law Journal", "S. Ill. U. L.J."),  # R. 6.1(a) spacing
        ("University of Chicago Law Review", "U. Chi. L. Rev."),  # T6
        ("Journal of Law, Economics, & Organization", "J.L. Econ. & Org."),  # T13
        ("Taxes: The Tax Magazine", "Taxes"),                     # T13 subtitle
        ("California Law Review", "Calif. L. Rev."),
        ("Southern California Law Review", "S. Cal. L. Rev."),
        ("Law and Contemporary Problems", "Law & Contemp. Probs."),
        ("Harvard Journal of Law & Public Policy", "Harv. J.L. & Pub. Pol’y"),
        ("Yale Journal on Regulation", "Yale J. on Regul."),
        ("Supreme Court Review", "Sup. Ct. Rev."),
        ("Harvard Law Review Forum", "Harv. L. Rev. F."),
        ("Northwestern University Law Review", "Nw. U. L. Rev."),
        ("George Washington Law Review", "Geo. Wash. L. Rev."),
        ("William & Mary Law Review", "Wm. & Mary L. Rev.")]:
    got = c.abbreviate_periodical(title)
    check(got == want, "periodical %r -> %r (got %r)" % (title, want, got))

# ---- court-and-date parentheticals ------------------------------------------------
FLAG = [
    ("See Smith v. Jones, 983 F.3d 1104 (2020).", "add the circuit"),
    ("See Smith v. Jones, 983 F.3d 1104, 1110 (2nd Cir. 2020).", "(2d Cir. 2020)"),
    ("See Smith v. Jones, 983 F.3d 1104 (C.A.9 2020).", "(9th Cir. 2020)"),
    ("See Roe v. Wade, 410 U.S. 113 (U.S. 1973).", "(1973)"),
    ("See Smith v. Jones, 400 F. Supp. 3d 100 (2019).", "add the court"),
    ("See Smith v. Jones, 400 F. Supp. 3d 100 (S.D. N.Y. 2019).", "(S.D.N.Y. 2019)"),
    ("See Smith v. Jones, 400 F. Supp. 3d 100 (D.Mass. 2019).", "(D. Mass. 2019)"),
    ("See People v. Doe, 600 N.W.2d 10 (Mich. Sup. Ct. 1999).", "(Mich. 1999)"),
    ("See People v. Doe, 600 N.W.2d 10 (1999).", "add the state"),
    ("See Doe v. Roe, 101 Mass. 20 (Mass. 1869).", "(1869)"),
    ("See Doe v. Roe, 81 Conn. App. 30 (App. Ct. 2004).", "(2004)"),
    ("See Doe v. Roe, 100 P.3d 5 (Calif. Ct. App. 2004).", "(Cal. Ct. App. 2004)"),
    ("See Doe v. Roe, 100 P.3d 5 (California Supreme Court 2004).", "(Cal. 2004)"),
    ("See Doe v. Roe, 100 F.3d 5 (Ninth Circuit 1996).", "(9th Cir. 1996)"),
    ("See Doe v. Roe, 100 F. Supp. 2d 5 (Southern District of New York 2000).", "(S.D.N.Y. 2000)"),
    ("See Doe v. Roe, 100 S.E.2d 5 (W.Va. 1960).", "(W. Va. 1960)"),
]
for text, fix in FLAG:
    r = c.court_paren_lint(text, L)
    check(len(r) == 1 and fix in r[0]["fix"], "court paren flagged: %s -> %s" % (text, fix))
SILENT = [
    "See Smith v. Jones, 983 F.3d 1104, 1110 (9th Cir. 2020).",
    "See Roe v. Wade, 410 U.S. 113, 153 (1973).",
    "People v. Doe, 600 N.W.2d 10 (Mich. 1999).",                       # highest court: state only
    "Doe v. Roe, 500 N.Y.S.2d 10 (App. Div. 1986).",                    # reporter names the state
    "Doe v. Roe, 81 Conn. App. 30 (2004).",                             # reporter names the court
    "Doe v. Roe, 101 Mass. 20 (1869).",
    "Doe v. Roe, 60 N.Y.S.2d 10 (Sup. Ct. 1946).",
    "Doe v. Roe, 130 S.W.3d 10 (Tex. App. 14th 2004).",                 # district of the court of appeals
    "Commonwealth v. Doe, 630 A.2d 10 (Pa. Super. Ct. 1993).",
    "United States v. Doe, 150 F.2d 10 (2d Cir. 1945).",
    "Doe v. Roe Co., 960 F.2d 10 (D.C. Cir. 1992) (Thomas, Circuit Justice).",
    "Roe’s, Inc. v. Doe (In re Doe), 130 B.R. 10, 12 (Bankr. D. Me. 1991).",
    "In re Estate of Doe, No. C7-96-1, 1997 WL 10 (Minn. Ct. App. Mar. 4, 1997).",
    "Doe v. Roe, 100 F. Supp. 2d 5 (N.D. W. Va. 2000).",
    "Erwin Chemerinsky, In Defense of Judicial Supremacy, 58 Wm. & Mary L. Rev. 1459 (2017).",
    "42 U.S.C. § 1983 (2018).",
    "Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803).",
    "Bush v. Gore, 531 U.S. 98, 121 S. Ct. 525 (2000).",
    "People v. Smith, 99 N.Y.2d 1, 750 N.Y.S.2d 1 (2002).",            # parallel cite
]
for text in SILENT:
    r = c.court_paren_lint(text, L)
    check(not r, "court paren silent: %s%s" % (text, (" — got: " + r[0]["problem"]) if r else ""))

# ---- case names -----------------------------------------------------------------
ABBREV = [
    ("See Brown v. Board of Education, 347 U.S. 483, 495 (1954).", "Brown v. Bd. of Educ."),
    ("See, e.g., West Virginia State Board of Education v. Barnette, 319 U.S. 624 (1943).",
     "W. Va. State Bd. of Educ. v. Barnette"),
    ("Planned Parenthood of Southeastern Pennsylvania v. Casey, 505 U.S. 833 (1992).",
     "Planned Parenthood of Se. Pa. v. Casey"),
    ("See National Federation of Independent Business v. Sebelius, 567 U.S. 519 (2012) (plurality opinion).",
     "Nat’l Fed’n of Indep. Bus. v. Sebelius"),
    ("Trustees of Dartmouth College v. Woodward, 17 U.S. (4 Wheat.) 518 (1819).",
     "Trs. of Dartmouth Coll. v. Woodward"),
    ("Center for Biological Diversity v. United States Department of the Interior, 1 F.3d 1 (D.C. Cir. 1990).",
     "Ctr. for Biological Diversity v. U.S. Dep’t of the Interior"),
    ("Cf. Motor Vehicle Manufacturers Ass’n v. State Farm Mutual Automobile Insurance Co., 463 U.S. 29 (1983).",
     "Motor Vehicle Mfrs. Ass’n v. State Farm Mut. Auto. Ins. Co."),
    ("See Austin v. Michigan Chamber of Commerce, 494 U.S. 652 (1990).", "Austin v. Mich. Chamber of Com."),
]
for text, want in ABBREV:
    r = c.case_name_abbrev_lint(text, L)
    check(len(r) == 1 and r[0]["fix"] == "cite as " + want,
          "case name abbreviated: %s%s" % (want, "" if r and r[0]["fix"] == "cite as " + want
                                            else " — got %r" % (r and r[0]["fix"])))
NOT_ABBREV = [
    "See Brown v. Bd. of Educ., 347 U.S. 483, 495 (1954).",
    "In Brown v. Board of Education, 347 U.S. 483 (1954), the Court held that segregation was unconstitutional.",
    "Brown v. Board of Education, 347 U.S. 483 (1954), held that separate is not equal.",
    "See Texas v. Johnson, 491 U.S. 397 (1989).",                         # a state as the whole party
    "See West v. Atkins, 487 U.S. 42 (1988); North v. Russell, 427 U.S. 328 (1976).",
    "See English v. Gen. Elec. Co., 496 U.S. 72 (1990).",
    "Doe v. County of Orange, 1 F.3d 1 (9th Cir. 1990).",                 # a place as the whole party
    "Doe v. District of Columbia, 1 F.3d 1 (D.C. Cir. 1990).",
    "Garcia-Lopez v. United States, 1 F.3d 1 (9th Cir. 1990).",
    "See Russian Federation v. Smith, 1 F.3d 1 (2d Cir. 1990).",
    "See Youngstown Sheet & Tube Co. v. Sawyer, 343 U.S. 579 (1952).",
    "Law v. Siegel, 571 U.S. 415 (2014).",
    "Doe v. City of New York, 1 F.3d 1 (2d Cir. 1990).",
    "Brief for the United States at 46, Moore v. United States, 602 U.S. 572 (2024).",
    "The decision in Penn Central Transportation Co. v. New York City, 438 U.S. 104 (1978), turned on expectations.",
]
for text in NOT_ABBREV:
    r = c.case_name_abbrev_lint(text, L)
    check(not r, "case name left alone: %s%s" % (text[:70], (" — got " + r[0]["fix"]) if r else ""))

RULES = [
    ("See Doe v. Commonwealth of Virginia, 1 F.3d 1 (4th Cir. 1990).", "R. 10.2.1(f)"),
    ("See Cheng et al. v. Seinfeld, 1 F.3d 1 (2d Cir. 1990).", "R. 10.2.1(a)"),
    ("United States of America v. Smith, 1 F.3d 1 (2d Cir. 1990).", "R. 10.2.1(f)"),
]
for text, rule in RULES:
    r = c.case_name_rules_lint(text, L)
    check(len(r) == 1 and rule in r[0]["problem"], "case-name rule %s: %s" % (rule, text))
for text in ["Commonwealth v. Doe, 450 A.2d 10 (Pa. Super. Ct. 1983).",
             "United States v. Roe Co. of America, 150 F.2d 10 (2d Cir. 1946).",
             "Smith v. Bank of the State of New York, 1 F.3d 1 (2d Cir. 1990)."]:
    check(not c.case_name_rules_lint(text, L), "case-name rules silent: %s" % text)

# ---- months ---------------------------------------------------------------------
for text, fix in [("Doe v. Roe, 2020 WL 1 (S.D.N.Y. September 5, 2020).", "Sep. 5, 2020"),
                  ("Smith, Title, N.Y. Times, January 3, 2021, at A1.", "Jan. 3, 2021"),
                  ("(last visited Sept. 5, 2025).", "Sep. 5, 2025")]:
    r = c.month_lint(text, L)
    check(len(r) == 1 and fix in r[0]["fix"], "month abbreviated: %s" % fix)
for text in ["On September 5, 2020, the court ruled.",
             "(quoting the order: “On September 5, 2020, the court ruled”)",
             "(last visited Sep. 5, 2025)."]:
    check(not c.month_lint(text, L), "month left alone: %s" % text)

# ---- the tables added for statutes and the rest (T1, T8, T9, T11, T14, T16) --------
check(len(t["T8"]["rows"]) == 41 and len(t["T9"]["rows"]) == 34 and len(t["T11"]["rows"]) == 21
      and len(t["T14"]["rows"]) == 28 and len(t["T16"]["lines"]) == 58,
      "T8, T9, T11, T14 and T16 have their rows")
t1c = c.bluebook_t1_codes()
check(t1c["edition"] == "22nd" and len(t1c["jurisdictions"]) == 60,
      "T1's code forms cover its 60 jurisdictions (T1.1, T1.2, T1.5, 51 + 6)")
t1 = c.bluebook_t1()
if t1 is not None:                        # the T1 pages themselves: private repository only
    check(json.loads(json.dumps(c.build_t1_codes(t1))) == t1c,
          "bluebook_t1_codes.json is what build_t1_codes() makes from the T1 pages")
codes = c._state_codes()
check(len([s for s in codes]) >= 51 and "S.C." in codes and "S.D." in codes,
      "every state's code forms are parsed, the singular 'Statutory compilation' heading included")
check(codes["Cal."]["Cal. Penal Code"] == {"West", "Deering"}, "California: subject codes with West or Deering")
check("N.Y. Penal Law" in codes["N.Y."] and "N.Y. Fam. Ct. Act" in codes["N.Y."] and "N.Y. C.P.L.R." in codes["N.Y."],
      "New York: consolidated laws, uncompiled acts and the C.P.L.R.")
check("Md. Code Ann., Crim. Law" in codes["Md."], "Maryland: 'Md. Code Ann., <subject>'")
check(codes["Fla."]["Fla. Stat."] == {""} and codes["Fla."]["Fla. Stat. Ann."] == {"West", "LexisNexis"},
      "Florida: official code without a publisher, annotated codes with one")
check(c.t1_page("N.Y.")[1]["title"].startswith("New York") and c.t1_page("texas")[1]["title"].startswith("Texas")
      and c.t1_page("federal")[1]["title"].startswith("T1.1"), "t1_page finds a jurisdiction by name or abbreviation")
check("Tex. <Subject> Code Ann. § x (West <year>)" in c.statute_forms("Texas"), "statute_forms lists T1.3's templates")
comma, bare = c._t8()
check("reh’g denied" in comma and "reh’g granted" in comma and "certifying question to" in bare
      and "certifying questions to" in bare and "aff’g" in bare, "T8 phrases sorted by whether a comma follows")

# Correct statute, rule, constitution and subdivision forms: no finding.
for text in [
        "42 U.S.C. § 1983.", "Civil Rights Act of 1964 § 701, 42 U.S.C. § 2000e.",
        "Oil Pollution Act, Okla. Stat. tit. 27A, § 1-1-101 (2020).", "15 U.S.C.A. § 78j (West).",
        "Housing Authorities Law, 35 Pa. Stat. Ann. § 1541 (West 2016).",
        "Civil Rights Act of 1964, Pub. L. No. 88-352, § 703, 78 Stat. 241, 255.",
        "N.C. Gen. Stat. § 14-17 (2023).", "15 U.S.C.S. § 78j (LexisNexis 2019 & Supp. 2024).",
        "Del. Code Ann. tit. 11, § 636 (2015).", "Ga. Code Ann. § 16-5-1 (2019).", "Cal. Veh. Code § 23152 (West 2021).",
        "Ind. Code Ann. § 35-42-1-1 (West Supp. 2024).", "Vt. Stat. Ann. tit. 13, § 2301 (2018 & Supp. 2023).",
        "Okla. Stat. tit. 21, § 701.7 (2021 & Supp. 2024) (effective Nov. 1, 2021).",
        "N.Y. Penal Law § 125.25 (McKinney 2024).", "Md. Code Ann., Crim. Law § 2-201 (West 2021).",
        "720 Ill. Comp. Stat. 5/9-1 (2020).", "18 Pa. Cons. Stat. § 2502 (2023).", "Tex. Penal Code Ann. § 19.02 (West 2019).",
        "Mass. Gen. Laws ch. 265, § 1 (2022).", "N.Y. C.P.L.R. 3211 (McKinney 2020).", "N.Y. Unconsol. Law § 9401 (McKinney 2020).",
        "Tex. Fam. Code Ann. § 6.001 (West 2020 & Supp. 2024–2025).", "Cal. Code Regs. tit. 22, § 1 (2020).",
        "Sherman Act, ch. 647, § 1, 26 Stat. 209, 209 (1890) (current version at 15 U.S.C. § 1).",
        "U.S. Const. art. I, § 8, cl. 3.", "U.S. Const. amend. XIV, § 1.", "U.S. Const. amends. V, VI.", "Cal. Const. art. I, § 7.",
        "Fed. R. Civ. P. 12(b)(6).", "Fed. R. Evid. 410.", "I.R.C. § 61.",
        "Restatement (Second) of Torts § 402A (A.L.I. 1965).",
        "Restatement (Second) of Conts. § 90 cmt. a, illus. 2 (A.L.I. 1981).",
        "Model Penal Code § 2.02 (A.L.I., Proposed Official Draft 1962).",
        "Model Rules of Pro. Conduct r. 1.7 cmt. (A.B.A. 2020).",
        "U.S. Sent’g Guidelines Manual § 3E1.1 (U.S. Sent’g Comm’n 2023).",
        "Jane Doe, A Title, 100 Harv. L. Rev. 1, 15 n.40 (1987).",
        "Id. § 7.", "Doe, supra note 5, ¶ 12.", "Del. Code Ann. tit. 11, §§ 631–636 (2015).",
        "42 U.S.C. §§ 2000e–2000e-17.", "42 U.S.C. §§ 2000e-2 to -3.", "28 U.S.C. §§ 1331, 1343(a)(3).",
        "28 U.S.C. § 1291(a)(1)–(b)(2).", "N.J. Stat. Ann. §§ 2C:11-3, -4, -5 (West 2015).",
        "Olmstead v. United States, 277 U.S. 438, 478 (1928) (Brandeis, J., dissenting).", "(Ginsburg & Kagan, JJ., dissenting)",
        "(Roberts, C.J., concurring)",
        "Betts v. Brady, 316 U.S. 455 (1942), overruled by Gideon v. Wainwright, 372 U.S. 335 (1963).",
        "Doe v. Roe, 1 F.3d 1 (2d Cir. 1990), cert. denied, 510 U.S. 1000 (1994).",
        "Doe v. Roe, 510 U.S. 1 (1994), aff’g 1 F.3d 1 (2d Cir. 1990).",
        "Section 1983 of title 42 provides a remedy.", "Cal. R. Ct. 8.500.", "1979 Ark. Acts 100."]:
    r = c.citation_form_lint(text, L)
    check(not r, "statute-side checks silent: %s%s" % (text[:70], (" — got " + r[0]["fix"]) if r else ""))

for text, rule, fix in [
        ("42 USC § 1983.", "cite-statute", "write U.S.C."),
        ("42 U.S.C. 1983.", "cite-statute", "write § before the section number"),
        ("42 U.S.C. sec. 1983.", "cite-statute", "write § (§§ for several)"),
        ("42 U.S.C.A. § 1983 (2018).", "cite-statute", "write (West 2018)"),
        ("42 U.S.C. § 1983 (West 2018).", "cite-statute", "cite U.S.C. with no publisher"),
        ("Pub. L. 91-190, 83 Stat. 852 (1970).", "cite-statute", "write Pub. L. No. 91-190"),
        ("IRC § 61.", "cite-statute", "write I.R.C. §"),
        ("FRCP 12(b)(6).", "cite-statute", "write Fed. R. Civ. P."),
        ("Restatement Second of Torts § 402A (A.L.I. 1965).", "cite-statute", "write Restatement (Second)"),
        ("Restatement (Second) of Torts § 402A (1965).", "cite-statute", "write (A.L.I. 1965)"),
        ("Restatement (Second) of Contracts § 71 (A.L.I. 1981).", "cite-statute", "write Conts."),
        ("Model Penal Code § 2.02 (Am. L. Inst. 1985).", "cite-statute", "write (A.L.I."),
        ("Cal. Pen. Code § 187 (West 2020).", "cite-statute", "write Cal. Penal Code"),
        ("Cal. Business and Professions Code § 17200 (West 2020).", "cite-statute", "write Cal. Bus. & Prof. Code"),
        ("Cal. Penal Code § 187 (2020).", "cite-statute", "write (Deering or West <year>)"),
        ("Cal. Penal Code § 187.", "cite-statute", "add (Deering or West <year>)"),
        ("N.Y. Penal Code § 125.25 (McKinney 2024).", "cite-statute", "write N.Y. Penal Law"),
        ("Tex. Penal Code § 19.02 (West 2019).", "cite-statute", "write Tex. Penal Code Ann."),
        ("Fla. Stat. § 776.012 (West 2023).", "cite-statute", "drop 'West'"),
        ("See Ky Rev. Stat. § 532.055 (2020).", "cite-statute", "write Ky. Rev. Stat. Ann."),
        ("Calif. Penal Code § 187 (West 2020).", "cite-statute", "write Cal. Penal Code"),
        ("U.S. Const. Art. I § 9, cl. 3.", "cite-constitution", "write U.S. Const. art. I, § 9, cl. 3"),
        ("U.S. Const. amend. 14.", "cite-constitution", "write U.S. Const. amend. XIV"),
        ("U.S. Const., art. I, sec. 8, Cl. 3.", "cite-constitution", "write U.S. Const. art. I, § 8, cl. 3"),
        ("See U.S. Constitution, Article III.", "cite-constitution", "write U.S. Const. art. III"),
        ("138 U. Pa. L. Rev. 1499, 1525 n. 80 (1990).", "cite-subdivision", "write n.N"),
        ("1 F.3d 1, 5 fn. 3 (2d Cir. 1990).", "cite-subdivision", "write n.3"),
        ("Id. at p. 45.", "cite-subdivision", "write at N"),
        ("Id. at § 7.", "cite-subdivision", "drop 'at'"),
        ("42 U.S.C. § 1981 et seq.", "cite-subdivision", "inclusively"),
        ("42 U.S.C. § 1981–1983.", "cite-subdivision", "write §§ 1981–1983"),
        ("42 U.S.C. §§ 1983.", "cite-subdivision", "write § 1983"),
        ("Smith v. Jones, 1 F.3d 1 (2d Cir. 1990), affirmed, 510 U.S. 1 (1994).", "cite-history", "write aff’d,"),
        ("Smith v. Jones, 1 F.3d 1 (2d Cir. 1990), cert. denied 510 U.S. 1000 (1994).", "cite-history", "write cert. denied,"),
        ("Smith v. Jones, 510 U.S. 1 (1994), rev’g, 1 F.3d 1 (2d Cir. 1990).", "cite-history", "write rev’g"),
        ("(Justice Scalia, dissenting)", "cite-judge", "write (Scalia, J., dissenting"),
        ("(Breyer, J. dissenting)", "cite-judge", "write (Breyer, J., dissenting"),
        ("(Roberts, CJ, concurring)", "cite-judge", "write (Roberts, C.J., concurring"),
        ("(Thomas and Alito, JJ., dissenting)", "cite-judge", "write (Thomas & Alito, JJ., dissenting")]:
    r = c.citation_form_lint(text, L)
    check(len(r) == 1 and r[0]["rule"] == rule and fix in r[0]["fix"],
          "%s flagged: %s%s" % (rule, text[:60], "" if len(r) == 1 and fix in r[0]["fix"]
                                 else " — got %r" % [x["fix"] for x in r]))

# ---- roll-up --------------------------------------------------------------------
many = {n: "See Brown v. Board of Education, 347 U.S. 483 (1954)." for n in range(1, 21)}
found, conv = c.citation_form_lint_doc(many)
check(len(found) == 12 and len(conv) == 1 and conv[0]["citation_form"],
      "twenty identical slips become twelve findings and one convention row")

# ---- rules database (own-words restatements) -----------------------------------
_rdb = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "bluebook_rules.json"),
                      encoding="utf-8"))
_recs = _rdb["rules"]
check(_rdb["edition"] == "22nd" and _rdb["count"] == len(_recs) > 1000, "rules database has its records")
check(len({r["id"] for r in _recs}) == len(_recs), "rules database ids are unique")
_ENUMS = {"source": {"rules", "bluepages"}, "strength": {"must", "should", "may", "info"},
          "checkable": {"pattern", "pattern+tables", "judgment", "source-needed", "not-a-check"}}
_bad = [r["id"] for r in _recs if any(r.get(k) not in v for k, v in _ENUMS.items())
        or not r.get("statement") or not r.get("url", "").startswith("https://www.legalbluebook.com/")
        or len(r.get("examples_right", [])) > 3 or len(r.get("examples_wrong", [])) > 3
        or len(r.get("statement", "")) < 20]
check(not _bad, "every rules-database record is well formed%s" % ("" if not _bad else ": %s" % _bad[:5]))
_tops = {re.match(r"B?(?:R\. )?(\d+)", r["id"]).group(1) for r in _recs if re.match(r"B?(?:R\. )?(\d+)", r["id"])}
check({str(n) for n in range(1, 24)} <= _tops, "rules database reaches every rule from 1 to 23")

# Where the database carries the Bluebook's own example citations (the private
# repository's copy), every correct one must pass every check. Bluepages examples
# are court-document text, so they run outside footnotes. One known exception: a
# tribal code section numbered '§ 1–101' (B22.2) reads as a range.
if any("examples_right" in r for r in _recs):
    _KNOWN = {"B22.2#2"}
    _fp = []
    for _i, _r in enumerate(_recs):
        if _r["id"] in _KNOWN:
            continue
        for _e in _r["examples_right"]:
            for _f in c.citation_form_lint(_e, {"footnote": _i + 1}, in_footnote=_r["source"] == "rules"):
                _fp.append("%s %s: %s" % (_r["id"], _f["rule"], _e[:70]))
    check(not _fp, "the Bluebook's own examples raise no finding%s" % ("" if not _fp else ": %s" % _fp[:5]))

# ---- model citations with their typeface ------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))
_TAG = {"i": "i", "u": "u", "sc": "smallCaps"}


def _untag(marked):
    """(plain text, typeface spans) from text tagged <i>, <u>, <sc>."""
    out, spans, stack, pos = [], [], [], 0
    for tok in re.split(r"(</?(?:i|u|sc)>)", marked.replace("\xa0", " ")):
        m = re.fullmatch(r"<(/?)(i|u|sc)>", tok)
        if not m:
            out.append(tok)
            pos += len(tok)
        elif not m.group(1):
            stack.append((m.group(2), pos))
        else:
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == m.group(2):
                    spans.append((stack[k][1], pos, {_TAG[m.group(2)]}))
                    stack.pop(k)
                    break
    return "".join(out), spans


def _no_findings(cites, in_footnote):
    bad = []
    for i, marked in enumerate(cites):
        s, sp = _untag(marked)
        bad += ["%s: %s" % (f["rule"], s[:60]) for f in c.citation_form_lint(s, {"note": i + 1}, in_footnote=in_footnote)]
        bad += ["%s: %s" % (f["rule"], s[:60]) for f in c.typeface_lint(s, sp, {"note": i + 1}, in_footnote)]
    return bad


_mc = json.load(open(os.path.join(_HERE, "bluebook_model_citations.json"), encoding="utf-8"))["citations"]
for _key, _fn in (("law_review", True), ("court_document", False)):
    _bad = _no_findings([e[_key] for e in _mc], _fn)
    check(len(_mc) >= 25 and not _bad, "model citations (%s): %d raise no finding%s"
          % (_key, len(_mc), "" if not _bad else ": %s" % _bad[:5]))

# The Bluebook's Quick Style Guide, where installed (private repository only).
_qsg_path = os.path.join(_HERE, "bluebook_quick_style_guide.json")
if os.path.exists(_qsg_path):
    _qsg = json.load(open(_qsg_path, encoding="utf-8"))["pages"]
    # One known exception: the Whitepages guide's U.N. example writes 'Sept.', where
    # T12 and the guide's other examples write 'Sep.', so the month check is right.
    _QSG_KNOWN = {_l for _p in _qsg.values() for _l in _p["text"].replace("\xa0", " ").split("\n")
                  if "U.N. Doc." in _l and "Sept." in _l}
    _QSG_KNOWN = {_l.strip() for _l in _QSG_KNOWN}
    for _key, _fn in (("whitepages", True), ("bluepages", False)):
        _plain, _ = _untag(_qsg[_key]["marked"])
        _lines = []
        _off = 0
        for _ln in _qsg[_key]["marked"].split("\n"):
            _s, _ = _untag(_ln.strip())
            if len(_s) > 25 and re.search(r"\d", _s) and _s not in _QSG_KNOWN \
                    and not _s.startswith(("The following", "This table", "For citations")):
                _lines.append(_ln.strip())
        _bad = _no_findings(_lines, _fn)
        check(len(_lines) > 40 and not _bad, "Quick Style Guide (%s): %d model citations raise no finding%s"
              % (_key, len(_lines), "" if not _bad else ": %s" % _bad[:5]))

print("\n%d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
