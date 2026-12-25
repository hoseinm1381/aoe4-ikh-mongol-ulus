# Ikh Mongol Ulus 0.1.18

Use Python 3.11+ with sga-archiver 0.3.0 on PATH. Install lupa for the
Lua 5.3 lookup test. Run these commands from the repository root with
the published 0.1.17 ZIP. No older package is needed.

    python release-build/test_build.py
    python release-build/test_monarch.py
    python release-build/monarch.py ikh_mongol_ulus-0.1.17.zip --out dist

The dispatcher now uses Squad_GetFirstEntity to transfer landmark ownership
to the Town Center cart before the original building disappears. Only the
dispatcher and its hash in garrison/civilizations.json change inside the SGA.
The build checks the final SGA against the archive tested in a private match.
The Dominion lookup and catalog flag stay unchanged.

In a private Standard match, deploy the starting Town Center, pack it while
it is your only landmark, move it and deploy it again. Check on both clients
that the cart survives, the player remains in the match and the new Town
Center appears at the destination.

To check in game, use Standard Skirmish, no Tuning Pack and Dominion.
Select Ikh Mongol Ulus against an AI. Check the Monarch objective,
select the Monarch and give a move order. Check that the selected unit
has a visible model with no red cube. For a control run, clear Dominion
before starting a new match.
