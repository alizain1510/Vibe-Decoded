import java.sql.*;

class Repo {
    ResultSet find(Statement st, String name) throws SQLException {
        return st.executeQuery("SELECT * FROM items WHERE name = '" + name + "'");
    }

    ResultSet safe(Connection c, String name) throws SQLException {
        PreparedStatement ps = c.prepareStatement("SELECT * FROM items WHERE name = ?");
        ps.setString(1, name);
        return ps.executeQuery();
    }
}
