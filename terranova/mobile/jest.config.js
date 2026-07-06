/** Lightweight unit-test harness for the mobile app's pure logic (M3 β.3).
 * Deliberately NOT the jest-expo preset: these tests exercise DB/native-free
 * modules (mappers, payload builders), so a plain node env + the Expo Babel
 * transform is enough and far faster than the platform-matrix preset. Add
 * jest-expo + a jsdom project later if/when we test components. */
module.exports = {
  testEnvironment: 'node',
  testMatch: ['**/src/**/*.test.ts'],
  transform: {
    '^.+\\.(t|j)sx?$': ['babel-jest', { presets: ['babel-preset-expo'] }],
  },
  moduleNameMapper: {
    '^@/(.*)$': '<rootDir>/src/$1',
  },
};
