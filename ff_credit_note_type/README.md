# FlousFlow Credit Note Classification

Adds a searchable classification to customer and vendor credit notes:

- **Price Discount** for a price adjustment that does not represent returned goods.
- **Product Return** for goods physically returned.

New manual credit notes default to **Price Discount**. Credit notes generated
from a validated stock return are marked **Product Return**. The classification
does not create stock movements by itself. Direct customer credit notes marked
as a product return are eligible for the existing Stock Auto Billing return
automation when that company setting is enabled.

The field appears in the credit note form and list, with search filters and a
group-by option. Existing credit notes are not reclassified during installation.
