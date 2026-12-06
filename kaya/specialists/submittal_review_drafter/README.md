# Submittal review drafter (#22)

`rules.py` sets the stamp from the compliance result: wrong product rejects; any mandatory deviation or missing item means revise and resubmit; only non-mandatory ones means approved as noted; none means approved. `mandatory` null counts as mandatory unless the item's note says advisory or optional. The model (light role) only words the comments; a comment with a number that is not in the item is replaced by a template, and every deviating or missing item always gets a comment.
