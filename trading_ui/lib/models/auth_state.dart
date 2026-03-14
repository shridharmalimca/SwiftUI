class AuthState {
  final bool loggedIn;
  final String userName;
  final String apiKey;
  final String apiSecret;
  final String accessToken;

  const AuthState({
    this.loggedIn = false,
    this.userName = '',
    this.apiKey = '',
    this.apiSecret = '',
    this.accessToken = '',
  });

  AuthState copyWith({
    bool? loggedIn,
    String? userName,
    String? apiKey,
    String? apiSecret,
    String? accessToken,
  }) =>
      AuthState(
        loggedIn: loggedIn ?? this.loggedIn,
        userName: userName ?? this.userName,
        apiKey: apiKey ?? this.apiKey,
        apiSecret: apiSecret ?? this.apiSecret,
        accessToken: accessToken ?? this.accessToken,
      );
}
