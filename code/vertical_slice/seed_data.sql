-- Deterministic synthetic seed. Fixture version: VS-1.0.0 (2026-12-12). All entities are fictional.
-- (a) Opening case: Mercia Legacy DB Plan, 90/100 certified at 31 Mar 2026, 93/106 rolled estimate at 30 Jun 2026.
-- (b) Hidden acceptance case: Plans A and B at 30 Sep 2026. B has only an annual valuation and no approved interim method.

INSERT INTO plans VALUES
 ('MLDB','Mercia Legacy DB Plan','Mercia Clearing Bank plc','DB','closed_to_accrual','GBP','Mercia Legacy DB Plan Trustee Board','TD-MLDB-1998-consolidated-2024'),
 ('MSPA','Mercia Staff Plan A','Mercia Clearing Bank plc','DB','closed_to_new','GBP','Mercia Staff Plan A Trustees','TD-MSPA-2003'),
 ('MSPB','Mercia Staff Plan B','Mercia Clearing Bank plc','DB','closed_to_accrual','GBP','Mercia Staff Plan B Trustees','TD-MSPB-2007');

INSERT INTO valuation_bases VALUES
 ('B-MLDB-F-2026','MLDB','funding','FV-2026.1','2026-03-31','2026-03-31',NULL,1,'RF-METHOD-MLDB-2026-01','Scheme Actuary','2026-05-15','MLDB funding valuation report 31 Mar 2026 (signed)'),
 ('B-MSPA-F-2026','MSPA','funding','FV-2026.1','2026-03-31','2026-03-31',NULL,1,'RF-METHOD-MSPA-2026-01','Scheme Actuary','2026-05-20','MSPA funding valuation report 31 Mar 2026 (signed)'),
 ('B-MSPB-F-2025','MSPB','funding','FV-2025.1','2025-12-31','2025-12-31',NULL,0,NULL,'Scheme Actuary','2026-03-28','MSPB funding valuation report 31 Dec 2025 (signed)');

INSERT INTO asset_positions VALUES
 ('AP-MLDB-20260331-1','MLDB','2026-03-31','2026-04-03',90,'GBP','Custodian monthly statement',1),
 ('AP-MLDB-20260630-1','MLDB','2026-06-30','2026-07-03',93,'GBP','Custodian monthly statement',1),
 ('AP-MSPA-20260930-1','MSPA','2026-09-30','2026-10-03',60,'GBP','Custodian monthly statement',1),
 ('AP-MSPB-20251231-1','MSPB','2025-12-31','2026-01-05',41,'GBP','Custodian monthly statement',1),
 ('AP-MSPB-20260930-1','MSPB','2026-09-30','2026-10-03',40,'GBP','Custodian monthly statement',1);

INSERT INTO liability_valuations VALUES
 ('LV-MLDB-20260331-C','B-MLDB-F-2026','MLDB','2026-03-31',NULL,'2026-05-15',100,'GBP','certified','Scheme Actuary','MLDB valuation report s.4 table 2'),
 ('LV-MLDB-20260630-E','B-MLDB-F-2026','MLDB','2026-03-31','2026-06-30','2026-07-08',106,'GBP','approved_estimate','Pensions Finance under RF-METHOD-MLDB-2026-01','MLDB roll-forward workbook v3'),
 ('LV-MSPA-20260331-C','B-MSPA-F-2026','MSPA','2026-03-31',NULL,'2026-05-20',62,'GBP','certified','Scheme Actuary','MSPA valuation report s.4'),
 ('LV-MSPA-20260930-E','B-MSPA-F-2026','MSPA','2026-03-31','2026-09-30','2026-10-06',64,'GBP','approved_estimate','Pensions Finance under RF-METHOD-MSPA-2026-01','MSPA roll-forward workbook v2'),
 ('LV-MSPB-20251231-C','B-MSPB-F-2025','MSPB','2025-12-31',NULL,'2026-03-28',50,'GBP','certified','Scheme Actuary','MSPB valuation report s.5'),
 ('LV-MSPB-20260930-U','B-MSPB-F-2025','MSPB','2025-12-31','2026-09-30','2026-10-07',52,'GBP','unapproved_estimate',NULL,'Analyst proxy spreadsheet (no approved method)');

INSERT INTO cash_obligations VALUES
 ('CO-MLDB-20260701-OPEN','MLDB','opening_cash','2026-07-01','2026-07-01T08:00',2.0,'GBP','Trustee bank account opening balance','2026-07-01','Bank statement 01 Jul 2026'),
 ('CO-MLDB-20260701-PEN','MLDB','outflow','2026-07-01','2026-07-01T10:00',1.2,'GBP','Monthly pensions payroll','2026-06-20','Payroll schedule Jul 2026'),
 ('CO-MLDB-20260702-TFR','MLDB','outflow','2026-07-02','2026-07-02T12:00',1.5,'GBP','Transfer values in payment','2026-06-28','Administrator payment request'),
 ('CO-MLDB-20260703-CON','MLDB','inflow','2026-07-03','2026-07-03T15:00',0.9,'GBP','Sponsor deficit contribution per schedule','2026-05-15','Schedule of contributions 2026');
