-- Earlier transport acknowledgements did not guarantee terminal suppression.
UPDATE prevention.delivery SET removed = false
WHERE withdrawn AND removed AND outcome IN ('accepted', 'unknown');
