# Takes back a link an eval case made (R14), leaving both tickets as the seed wrote them: the
# relation, the journal entries Redmine logged for it, and the tickets' "updated" times. Through
# the API, removing a link logs two more entries, and no call deletes an entry with details.
# Run by coworkers_devseed.writers.redmine.unlink through `rails runner`; prints "undone" or
# "gone".
relation = IssueRelation.find_by(id: Integer(ENV.fetch("UNLINK_RELATION")))
unless relation
  puts "gone"
  exit
end
ids = [relation.issue_from_id, relation.issue_to_id]
since = Time.iso8601(ENV.fetch("UNLINK_SINCE"))
IssueRelation.where(id: relation.id).delete_all # no callbacks: they would journal the removal

# Only the entries this link added: no comment, and every detail a relation to the other ticket.
Journal.where(journalized_type: "Issue", journalized_id: ids).where("created_on >= ?", since)
       .includes(:details).each do |journal|
  other = (ids - [journal.journalized_id]).first.to_s
  next unless journal.notes.blank? && journal.details.any? &&
              journal.details.all? { |d| d.property == "relation" && [d.value, d.old_value].include?(other) }
  JournalDetail.where(journal_id: journal.id).delete_all
  Journal.where(id: journal.id).delete_all
end

# The "updated" time Redmine moved: back to the latest entry left, or the ticket's creation.
ids.each do |id|
  issue = Issue.find(id)
  last = Journal.where(journalized_type: "Issue", journalized_id: id).maximum(:created_on)
  Issue.where(id: id).update_all(updated_on: [last, issue.created_on].compact.max)
end
puts "undone"
