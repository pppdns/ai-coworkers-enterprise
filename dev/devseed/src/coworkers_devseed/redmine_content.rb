# The seed's tickets (R7c), piped to `rails runner -` by writers/redmine.py. It reads the
# tickets the writer copied into the container (SEED_TICKETS, JSON), on a tracker holding only
# the structure, and writes each with its own times: the ticket, its journal (comments and
# status or assignee changes, as journal details) and its relations. Records are made
# directly, with explicit times, rather than through Redmine's update path, which stamps
# everything with the current time. Every ticket must get its planned number.
require "json"

data = JSON.parse(File.read(ENV.fetch("SEED_TICKETS")))
abort "the tracker already holds tickets; content is written on the bare structure only" if Issue.exists?

def t(value) = Time.iso8601(value)
users = Hash.new { |h, login| h[login] = User.find_by!(login: login) }
statuses = Hash.new { |h, name| h[name] = IssueStatus.find_by!(name: name) }
priorities = Hash.new { |h, name| h[name] = IssuePriority.find_by!(name: name) }
trackers = Hash.new { |h, name| h[name] = Tracker.find_by!(name: name) }
projects = Hash.new { |h, key| h[key] = Project.find_by!(identifier: key) }

Mailer.with_deliveries(false) do ActiveRecord::Base.transaction do
  issues = {}
  data["tickets"].each do |d|
    created = t(d["at"])
    issue = Issue.new(
      project: projects[d["project"]], tracker: trackers[d["tracker"]],
      author: users[d["by"]], subject: d["subject"], description: d["description"],
      priority: priorities[d["priority"]], status: statuses[d["first_status"]],
      is_private: d["private"], start_date: created.to_date,
    )
    issue.assigned_to = d["first_assignee"] && users[d["first_assignee"]]
    issue.created_on = issue.updated_on = created
    issue.save!(validate: false) # the structure made every assignee assignable; checked later
    raise "#{d["key"]} got ##{issue.id}, planned ##{d["number"]}" if issue.id != d["number"]

    status, assignee, closed_on, updated = issue.status, issue.assigned_to, nil, created
    d["journal"].each do |e|
      at = t(e["at"])
      journal = Journal.new(journalized: issue, user: users[e["by"]], notes: e["text"])
      journal.created_on = journal.updated_on = at
      if e["status"] && e["status"] != status.name
        new_status = statuses[e["status"]]
        journal.details.build(property: "attr", prop_key: "status_id",
                              old_value: status.id.to_s, value: new_status.id.to_s)
        status = new_status
        closed_on = at if status.is_closed? && closed_on.nil?
        closed_on = nil unless status.is_closed?
      end
      if e["assignee"] && e["assignee"] != assignee&.login
        new_assignee = users[e["assignee"]]
        journal.details.build(property: "attr", prop_key: "assigned_to_id",
                              old_value: assignee&.id&.to_s, value: new_assignee.id.to_s)
        assignee = new_assignee
      end
      next if journal.notes.blank? && journal.details.empty? # nothing Redmine would record

      journal.save!(validate: false)
      updated = at
    end
    closed_on ||= created if status.is_closed?
    # update_all, since update_columns matches no row on a ticket just made in this transaction
    changed = Issue.where(id: issue.id).update_all(
      status_id: status.id, assigned_to_id: assignee&.id, closed_on: closed_on,
      created_on: created, updated_on: updated
    )
    raise "#{d["key"]}: its final state wasn't written" if changed != 1
    issues[d["key"]] = issue
  end

  # Inserted as rows: a relation's callbacks would journal and re-save both tickets now.
  rows = data["relations"].map do |r|
    { issue_from_id: issues.fetch(r["from"]).id, issue_to_id: issues.fetch(r["to"]).id,
      relation_type: r["kind"] }
  end
  IssueRelation.insert_all!(rows) unless rows.empty?
end end
puts "tickets written: #{data["tickets"].size}, relations: #{data["relations"].size}"
