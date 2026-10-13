"""Builds questions.json — the labelled benchmark dataset.

Labels were assigned by reading every passage of both judgments in order
(see labels_audit.csv for the text of each labelled passage), before and
independently of any retrieval run. No system ranking or keyword search was
used to choose questions or labels.
"""
import json
from pathlib import Path

A = "upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_dde485b2"  # Arnesh Kumar v. State of Bihar (2014)
D = "upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_7ae65c23"  # D.K. Basu v. State of West Bengal (1996)
NAME = {A: "Arnesh Kumar v. State of Bihar (2014)", D: "D.K. Basu v. State of West Bengal (1996)"}


def ids(case, *n):
    return [f"{case}__chunk_{i}" for i in n]


Q = [
    # Arnesh Kumar
    ("ak01", "How many people were arrested across India in 2012 for offences under Section 498-A, and what share of them were women?", [A], ids(A, 6, 7),
     "#6: 1,97,762 persons arrested in 2012 (NCRB Crime in India 2012); #7: nearly a quarter were women (47,951)."),
    ("ak02", "What are the charge-sheeting and conviction rates in cases under Section 498A IPC?", [A], ids(A, 8),
     "#8: charge-sheeting 93.6%, conviction rate only 15%."),
    ("ak03", "How does the Court describe the misuse of the dowry-harassment provision against husbands and their relatives?", [A], ids(A, 5, 6),
     "#5: used as weapons rather than shield by disgruntled wives; simplest way to harass is to get the husband and relatives arrested; #6: bed-ridden grandparents and sisters living abroad are arrested."),
    ("ak04", "What allegations did the wife make against the appellant in Arnesh Kumar?", [A], ids(A, 2, 3),
     "#2: demand of Rs 8 lakh, a Maruti car, an air-conditioner and TV by the in-laws; #3: appellant supported his mother, threatened to marry another woman; she was driven out for non-fulfilment of the dowry demand."),
    ("ak05", "Does a police officer have to record reasons in writing when deciding not to arrest someone?", [A], ids(A, 20, 21, 24),
     "#20: proviso - record reasons in writing for not making the arrest; #21: continuation of that proviso; #24: law further requires police to record reasons for not making the arrest."),
    ("ak06", "What questions should a police officer ask himself before deciding to arrest a person?", [A], ids(A, 24, 25),
     "#24: the officer must put a question to himself - why arrest? Is it really...; #25: ...required? What purpose will it serve? What object will it achieve?"),
    ("ak07", "What must a Magistrate do before authorising further detention of an arrested accused?", [A], ids(A, 29, 30, 31, 34, 35),
     "#29: be satisfied the arrest is legal and Section 41 is complied with, else duty bound not to authorise; #30: police furnish facts, reasons and conclusions and the Magistrate must be satisfied; #31: record own satisfaction, never on the ipse dixit of the police; #34: peruse the materials and record satisfaction in writing; #35: limited judicial scrutiny of the reasons."),
    ("ak08", "When is the police required to issue a notice of appearance instead of arresting a person?", [A], ids(A, 36, 37, 39, 40),
     "#36-#37: Section 41A text - in all cases where arrest is not required under s.41(1), issue a notice directing the person to appear; #39-#40: Court's reading - police required to issue a notice directing the accused to appear at a specified place and time."),
    ("ak09", "Within what period must a decision not to arrest an accused be forwarded to the Magistrate?", [A], ids(A, 46),
     "#46: direction (5) - within two weeks from institution of the case, extendable by the Superintendent of Police for recorded reasons."),
    ("ak10", "What consequences do police officers face if they do not follow the arrest directions in Arnesh Kumar?", [A], ids(A, 47, 48),
     "#47: direction (7) - failure to comply renders the officers liable for...; #48: departmental action and contempt of court before the High Court."),
    ("ak11", "Do the Arnesh Kumar arrest directions apply only to dowry harassment cases?", [A], ids(A, 49),
     "#49: directions apply not only to s.498-A IPC / s.4 Dowry Prohibition Act but to all offences punishable with imprisonment up to seven years."),
    ("ak12", "What was the final outcome of the appeal in Arnesh Kumar?", [A], ids(A, 50, 51),
     "#50: provisional bail granted on 31 Oct 2013 - 'We make this'; #51: order absolute; 'In the result, we allow this appeal ... with the directions aforesaid'."),
    # Both judgments
    ("x01", "Within how many hours must an arrested person be produced before a Magistrate, and which constitutional and statutory provisions require it?", [A, D],
     ids(A, 26, 27) + ids(D, 32, 33, 37, 38),
     "Arnesh #26-#27: Article 22(2) and s.57 CrPC, without unnecessary delay and not beyond 24 hours excluding journey; D.K. Basu #32-#33: Article 22(2), within 24 hours excluding journey; #37-#38: s.56 produce before a Magistrate without unnecessary delay, s.57 echoes Article 22(2)."),
    # D.K. Basu
    ("dk01", "How did the D.K. Basu case come before the Supreme Court, and what did the original letter ask the Court to do?", [D], ids(D, 1, 2, 3, 4),
     "#1: Executive Chairman, Legal Aid Services West Bengal wrote to the CJI on 26 Aug 1986 about news of deaths in police lock-ups; #2: develop custody jurisprudence and compensation; #3: accountability; asked that the letter be treated as a PIL writ petition; #4: letter treated as a writ petition, notice issued 9.2.1987."),
    ("dk02", "How does Article 21 of the Constitution protect a person in custody against torture?", [D], ids(D, 30, 31, 54, 55, 109),
     "#30-#31: Article 21 includes the right to live with human dignity and a guarantee against torture and assault by the State; #54-#55: any torture or cruel, inhuman treatment falls within the inhibition of Article 21, during investigation or interrogation; #109: torture is offensive to Article 21."),
    ("dk03", "What safeguards does Article 22 give a person who has been arrested?", [D], ids(D, 31, 32, 33),
     "#31: Article 22 - not detained without being informed of the grounds; #32: right to consult a legal practitioner; produced before the nearest Magistrate within 24 hours; #33: excluding journey time."),
    ("dk04", "Which provisions of the Code of Criminal Procedure protect a person at the time of arrest?", [D], ids(D, 34, 35, 36, 37, 38),
     "#34: Chapter V CrPC - powers of arrest and safeguards; #35: s.41, s.46; #36: s.49, s.50; #37: s.50 bail information, s.56; #38: s.57, ss.53, 54, 167, s.176 inquiry into death in custody."),
    ("dk05", "What did the Law Commission's 113th Report propose about injuries suffered in police custody?", [D], ids(D, 12, 86, 87, 88, 89),
     "#12: 113th Report on injuries in police custody suggesting s.114-B Evidence Act; #86-#87: recommended insertion of s.114B - prosecution of a police officer, injury during custody; #88: court may presume the injury was caused by the officer having custody; #89: regard to relevant circumstances; change of burden of proof."),
    ("dk06", "According to the National Police Commission, in which circumstances is an arrest during investigation justified?", [D], ids(D, 42, 43, 44),
     "#42: Third Report of the National Police Commission - arrest justified in the following circumstances: (1) grave offence...; #43: (ii) likely to abscond, (iii) violent behaviour; #44: (iv) habitual offender; record reasons for arrest in the case diary."),
    ("dk07", "What was the Supreme Court's final decision in the Shyamsunder Trivedi custodial death case discussed in D.K. Basu?", [D], ids(D, 83, 84, 85),
     "#83: State appeal allowed, acquittal set aside, convicted incl. s.304 Part II/34 IPC; #84: sentenced to imprisonment and fines of Rs 20,000-50,000, fine paid to the heirs of Nathu Banjara as compensation; #85: trial court to ensure payment reaches the heirs."),
    ("dk08", "Why do prosecutions of police officers for custodial torture so often end in acquittal?", [D], ids(D, 64, 65, 66, 67),
     "#64-#65: no direct evidence; lock-up away from public gaze; witnesses are policemen or co-prisoners reluctant to testify; #66: police are in charge of station records and manipulate them; #67: consequently prosecutions generally result in acquittal."),
    ("dk09", "Can the State use torture or third-degree methods when interrogating suspected terrorists?", [D], ids(D, 109, 110, 111, 112, 113),
     "#109: torture impermissible even for such crime suspects, offensive to Article 21; #110: cannot be tortured or subjected to third-degree methods to extract information; #111-#112: State terrorism is no answer to terrorism; agencies must act within the law; #113: a terrorist's violations do not justify violating his human rights."),
    ("dk10", "Do the custodial safeguards also apply to agencies other than the police, such as the Enforcement Directorate or the CBI?", [D], ids(D, 95, 96, 97, 99, 126),
     "#95-#96: other governmental authorities (DRI, ED, Coast Guard, CRPF, BSF, CISF, CBI, CID...) have power to detain and interrogate; #97: torture and death in their custody too; #99: protecting arrested persons in such cases is a genuine need; #126: requirements apply with equal force to other governmental agencies."),
    ("dk11", "Who must be told when a person is arrested, and how quickly if that person lives outside the district?", [D], ids(D, 118, 119, 120),
     "#118: requirement (3) - a friend or relative informed as soon as practicable; #119: requirement (4) - if outside the district, notified through the Legal Aid Organisation and police station telegraphically within 8 to 12 hours; #120: continuation, and (5) arrestee told of this right."),
    ("dk12", "What must a memo of arrest record, and who must attest and sign it?", [D], ids(D, 114, 115, 117),
     "#114: officer should prepare a memo of arrest on a witness (family member or respectable local person); #115: date and time recorded, countersigned by the arrestee; #117: requirement (2) - attested by at least one witness, countersigned, contains time and date."),
    ("dk13", "How often must an arrested person be medically examined while in custody, and by whom?", [D], ids(D, 122, 123),
     "#122: requirement (8) - medical examination by a trained doctor every 48 hours; #123: doctor on the panel approved by the Director, Health Services."),
    ("dk14", "Is a person under arrest allowed to meet a lawyer during police interrogation?", [D], ids(D, 94, 95, 123, 124),
     "#94-#95: presence of the arrestee's counsel at some point during interrogation may deter third-degree methods; #123-#124: requirement (10) - may meet his lawyer during interrogation, though not throughout."),
    ("dk15", "What penalties apply to an official who does not comply with the D.K. Basu arrest requirements?", [D], ids(D, 125, 126),
     "#125: failure to comply - departmental action and contempt of court; #126: contempt proceedings in any High Court with territorial jurisdiction."),
    ("dk16", "Is the defence of sovereign immunity available to the State when it violates the fundamental right to life?", [D], ids(D, 141, 143, 144, 176, 180),
     "#141: sovereign immunity not available for violation of Article 21; #143-#144: Kasturilal confined to tort - no application in the constitutional remedy under Articles 32/226; #176: public-law remedy on strict liability; sovereign immunity does not apply; #180: strict liability; defence of sovereign immunity not available."),
    ("dk17", "Why is monetary compensation in public law, rather than only a civil suit for damages, an appropriate remedy for custodial death?", [D], ids(D, 134, 135, 151, 152, 153, 154),
     "#134-#135: victim must be compensated; court must give compensatory relief under public law, not stop at a declaration; #151-#152: civil action is long drawn; monetary compensation is at times the only effective remedy; #153-#154: not enough to relegate the heirs to a civil suit (Nilabati Behera)."),
]

DESCRIPTION = (
    "30 legal research questions over the current ChronoLegal corpus (2 judgments, 238 passages). "
    "Relevance labels were assigned by Claude (AI assistant) by reading every passage of both judgments in order, "
    "before and independently of any retrieval run; no system ranking or keyword search was used to choose questions "
    "or labels. A passage is relevant if it contains a substantive part of the answer; passages overlap, so an answer "
    "split across a boundary marks both. All questions search the whole corpus (case_id null). Labels should be "
    "reviewed by a human before the results are relied on."
)

data = {"name": "chronolegal-retrieval-2026-10-12", "version": "1", "description": DESCRIPTION, "questions": []}
for qid, text, cases, rel, note in Q:
    assert len(set(rel)) == len(rel), qid
    data["questions"].append({
        "id": qid, "question": text, "relevant_passage_ids": rel, "case_id": None,
        "source_case_ids": cases, "source_cases": [NAME[c] for c in cases],
        "notes": "Verified against passage text: " + note,
    })
out = Path(__file__).with_name("questions.json")
out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
print(len(Q), "questions,", sum(len(x[3]) for x in Q), "labelled passages,", len({p for x in Q for p in x[3]}), "distinct")
