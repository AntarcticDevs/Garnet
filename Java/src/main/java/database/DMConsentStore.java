package database;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.HashSet;
import java.util.Set;

public final class DMConsentStore {

    private DMConsentStore() {
    }

    public static boolean hasConsent(String guildId, String userId) throws SQLException {
        try (Connection connection = Database.getConnection();
                PreparedStatement statement = connection.prepareStatement(
                        "SELECT 1 FROM dm_consents WHERE guild_id=? AND user_id=?")) {
            statement.setString(1, guildId);
            statement.setString(2, userId);
            try (ResultSet result = statement.executeQuery()) {
                return result.next();
            }
        }
    }

    public static Set<String> optedInUserIds(String guildId) throws SQLException {
        Set<String> userIds = new HashSet<>();
        try (Connection connection = Database.getConnection();
                PreparedStatement statement = connection.prepareStatement(
                        "SELECT user_id FROM dm_consents WHERE guild_id=?")) {
            statement.setString(1, guildId);
            try (ResultSet result = statement.executeQuery()) {
                while (result.next()) {
                    userIds.add(result.getString("user_id"));
                }
            }
        }
        return userIds;
    }

    public static void setConsent(String guildId, String userId, boolean enabled) throws SQLException {
        String sql = enabled
                ? "INSERT OR IGNORE INTO dm_consents (guild_id,user_id) VALUES (?,?)"
                : "DELETE FROM dm_consents WHERE guild_id=? AND user_id=?";
        try (Connection connection = Database.getConnection();
                PreparedStatement statement = connection.prepareStatement(sql)) {
            statement.setString(1, guildId);
            statement.setString(2, userId);
            statement.executeUpdate();
        }
    }

    public static long startAudit(String guildId, String actorId, String action,
                                  String recipientId, int recipientCount) throws SQLException {
        try (Connection connection = Database.getConnection();
                PreparedStatement insert = connection.prepareStatement("""
                        INSERT INTO dm_audit_log
                            (guild_id,actor_id,action,recipient_id,recipient_count)
                        VALUES (?,?,?,?,?)
                        """)) {
            insert.setString(1, guildId);
            insert.setString(2, actorId);
            insert.setString(3, action);
            insert.setString(4, recipientId);
            insert.setInt(5, recipientCount);
            insert.executeUpdate();
            try (Statement query = connection.createStatement();
                    ResultSet result = query.executeQuery("SELECT last_insert_rowid()")) {
                if (!result.next()) {
                    throw new SQLException("Couldn't retrieve the DM audit ID.");
                }
                return result.getLong(1);
            }
        }
    }

    public static void completeAttempt(long auditId, boolean delivered) throws SQLException {
        try (Connection connection = Database.getConnection();
                PreparedStatement statement = connection.prepareStatement("""
                        UPDATE dm_audit_log
                        SET delivered_count=delivered_count+?,
                            failed_count=failed_count+?,
                            status=CASE
                                WHEN delivered_count+failed_count+1 >= recipient_count THEN 'COMPLETED'
                                ELSE status
                            END
                        WHERE id=?
                        """)) {
            statement.setInt(1, delivered ? 1 : 0);
            statement.setInt(2, delivered ? 0 : 1);
            statement.setLong(3, auditId);
            statement.executeUpdate();
        }
    }
}
