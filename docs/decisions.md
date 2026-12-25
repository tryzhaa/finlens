# Decisions

## Week 1
- **Masking:** vendor names and vendor GSTINs are business identifiers and stay. Phone, email, standalone PAN, UPI ID and bank account are personal and get tokenised. A GSTIN contains a PAN, so the PAN rule must not match inside it.
- **Split by template:** training documents use templates T1-T4; dev and test use T5-T6. A model cannot score well by memorising a layout.
