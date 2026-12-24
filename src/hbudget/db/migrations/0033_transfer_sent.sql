-- 0033: a transfer to a credit card that was sent and has not posted yet (D-134): how much, and since when. A mark
-- only: the forecast still counts the card's bucket until a payment clears it.
ALTER TABLE accounts ADD COLUMN transfer_sent INTEGER NOT NULL DEFAULT 0;
ALTER TABLE accounts ADD COLUMN transfer_sent_on TEXT;
