# The seed's Redmine setup that has no API (R6b), piped to `rails runner -` by seeders/redmine.py with
# its values in the environment. Safe to rerun: it only sets what differs.
#   - the first admin: Redmine's migrations make `admin`/`admin` with a forced password change;
#     it becomes SEED_ADMIN_LOGIN with SEED_ADMIN_PASSWORD
#   - the REST API on, sign-in required, no self-registration, Markdown text
#   - Redmine's default data in English (trackers, statuses, roles, priorities), once
#   - the extra trackers SEED_TRACKERS (space-separated), with Bug's workflows
#   - the roles private tickets need: Developer sees them all, Assignee only its own
login = ENV.fetch("SEED_ADMIN_LOGIN")
admin = User.find_by(login: login) || User.find_by(login: "admin")
raise "no admin account to take over" if admin.nil?

admin.login = login
admin.firstname = ENV.fetch("SEED_ADMIN_FIRSTNAME")
admin.lastname = ENV.fetch("SEED_ADMIN_LASTNAME")
admin.mail = ENV.fetch("SEED_ADMIN_MAIL")
admin.password = admin.password_confirmation = ENV.fetch("SEED_ADMIN_PASSWORD")
admin.must_change_passwd = false
admin.admin = true
admin.status = User::STATUS_ACTIVE
admin.save!

Setting.rest_api_enabled = "1"
Setting.login_required = "1"
Setting.self_registration = "0"
Setting.text_formatting = "common_mark" # the seed's text is Markdown (R7c)
Setting.cross_project_issue_relations = "1" # escalations in support link bugs elsewhere (R14)

Redmine::DefaultData::Loader.load("en") if Redmine::DefaultData::Loader.no_data?

bug = Tracker.find_by!(name: "Bug")
ENV.fetch("SEED_TRACKERS").split.each do |name|
  tracker = Tracker.find_by(name: name) || Tracker.create!(name: name, default_status: bug.default_status)
  # also when a run stopped between making the tracker and copying its workflows
  WorkflowRule.copy(bug, nil, tracker, nil) unless WorkflowRule.exists?(tracker_id: tracker.id)
end

# Roles for the seed's private tickets (R6c): the owner team (Developer) sees every private
# ticket of its project; a ticket's assignee from another team gets Assignee, which can work on
# tickets like a Developer but sees only the private ones it filed or is assigned.
developer = Role.find_by!(name: "Developer")
developer.update!(issues_visibility: "all") unless developer.issues_visibility == "all"
assignee = Role.find_by(name: "Assignee") || Role.new(name: "Assignee")
assignee.assignable = true
assignee.issues_visibility = "default"
assignee.permissions = developer.permissions
assignee.save! if assignee.changed?
WorkflowRule.copy(nil, developer, nil, assignee) unless WorkflowRule.exists?(role_id: assignee.id)

puts "redmine setup done"
