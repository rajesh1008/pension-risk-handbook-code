-- Blind retest seed BR-1.0.0 seed=2027 variant=MISSING_ASSET_FEED. Synthetic.
INSERT INTO plans VALUES
 ('MAEQ','Mercia Staff Plan AEQ','Mercia Clearing Bank plc','DB','closed_to_new','GBP','MAEQ Trustees','TD-MAEQ'),
 ('MBXY','Mercia Staff Plan BXY','Mercia Clearing Bank plc','DB','closed_to_accrual','GBP','MBXY Trustees','TD-MBXY');
INSERT INTO valuation_bases VALUES
 ('B-MAEQ','MAEQ','funding','FV-X.1','2027-03-31','2027-03-31',NULL,1,'RF-METHOD-MAEQ-01','Scheme Actuary','2027-05-20','MAEQ valuation report (signed)'),
 ('B-MBXY','MBXY','funding','FV-Y.1','2026-12-31','2026-12-31',NULL,1,'RF-METHOD-MBXY-01','Scheme Actuary','2027-03-21','MBXY valuation report (signed)');
INSERT INTO asset_positions VALUES
 ('AP-MAEQ-NOW','MAEQ','2027-09-30','2027-10-03',110.6,'GBP','Custodian monthly statement',1),
 ('AP-MBXY-PREV','MBXY','2027-08-31','2027-09-03',63.9,'GBP','Custodian monthly statement',1);
INSERT INTO liability_valuations VALUES
 ('LV-MAEQ-C','B-MAEQ','MAEQ','2027-03-31',NULL,'2027-05-20',105.6,'GBP','certified','Scheme Actuary','MAEQ valuation report'),
 ('LV-MAEQ-E','B-MAEQ','MAEQ','2027-03-31','2027-09-30','2027-10-06',111.5,'GBP','approved_estimate','Pensions Finance under RF-METHOD-MAEQ-01','MAEQ roll-forward workbook'),
 ('LV-MBXY-C','B-MBXY','MBXY','2026-12-31',NULL,'2027-03-21',67,'GBP','certified','Scheme Actuary','MBXY valuation report'),
 ('LV-MBXY-E','B-MBXY','MBXY','2026-12-31','2027-09-30','2027-10-06',67.4,'GBP','approved_estimate','Pensions Finance under RF-METHOD-MBXY-01','MBXY estimate workbook');
