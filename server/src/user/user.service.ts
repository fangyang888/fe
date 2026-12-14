import {
  Injectable,
  NotFoundException,
  BadRequestException,
  ForbiddenException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { In, Repository } from 'typeorm';
import { User } from './user.entity';
import { Role } from '../role/role.entity';
import { hashPassword } from '../auth/password.util';

@Injectable()
export class UserService {
  constructor(
    @InjectRepository(User) private readonly userRepo: Repository<User>,
    @InjectRepository(Role) private readonly roleRepo: Repository<Role>,
  ) {}

  /** 登录用：按 openid 查，不存在则创建（默认无角色 / 普通用户） */
  async findOrCreateByOpenid(openid: string, unionid?: string): Promise<User> {
    let user = await this.userRepo.findOne({ where: { openid } });
    if (!user) {
      user = this.userRepo.create({ openid, unionid, roles: [] });
      user = await this.userRepo.save(user);
      // 重新查一次以带出 eager 的 roles 关系
      user = await this.findById(user.id);
    }
    return user;
  }

  async findById(id: number): Promise<User> {
    const user = await this.userRepo.findOne({ where: { id } });
    if (!user) throw new NotFoundException('用户不存在');
    return user;
  }

  /** 按后台账号查询，显式带出 password（默认 select:false）+ 角色 + 权限 */
  findByUsername(username: string): Promise<User | null> {
    return this.userRepo
      .createQueryBuilder('user')
      .addSelect('user.password')
      .leftJoinAndSelect('user.roles', 'role')
      .leftJoinAndSelect('role.permissions', 'permission')
      .where('user.username = :username', { username })
      .getOne();
  }

  /** 分页列表（后台用） */
  async findAll(page = 1, pageSize = 20) {
    const [list, total] = await this.userRepo.findAndCount({
      order: { id: 'DESC' },
      skip: (page - 1) * pageSize,
      take: pageSize,
    });
    return { list, total, page, pageSize };
  }

  async update(id: number, data: Partial<User>): Promise<User> {
    const user = await this.findById(id);
    Object.assign(user, data);
    return this.userRepo.save(user);
  }

  /** 个人资料只能修改白名单字段，禁止修改角色、手机号或账号密码。 */
  async updateProfile(id: number, data: { nickname?: unknown; avatar?: unknown; gender?: unknown }) {
    const changes: Partial<User> = {};
    if (data.nickname !== undefined) {
      if (typeof data.nickname !== 'string' || !data.nickname.trim() || Array.from(data.nickname.trim()).length > 30) {
        throw new BadRequestException('昵称须为 1–30 个字符');
      }
      changes.nickname = data.nickname.trim();
    }
    if (data.avatar !== undefined) {
      if (typeof data.avatar !== 'string' || data.avatar.length > 255 || !/^https:\/\/[^\s]+$/.test(data.avatar)) {
        throw new BadRequestException('请先上传头像，不能使用临时图片地址');
      }
      changes.avatar = data.avatar;
    }
    if (data.gender !== undefined) {
      if (typeof data.gender !== 'number' || ![0, 1, 2].includes(data.gender)) throw new BadRequestException('性别选项无效');
      changes.gender = data.gender;
    }
    return this.update(id, changes);
  }

  /** 给用户分配角色（整体覆盖） */
  async assignRoles(userId: number, roleIds: number[]): Promise<User> {
    const user = await this.findById(userId);
    const roles = roleIds.length
      ? await this.roleRepo.find({ where: { id: In(roleIds) } })
      : [];
    user.roles = roles;
    return this.userRepo.save(user);
  }

  /** 启用 / 禁用 */
  async setStatus(id: number, status: number): Promise<User> {
    return this.update(id, { status });
  }

  /** 超级管理员重置后台账号密码，不向调用方返回密码或哈希。 */
  async changePassword(actorId: number, id: number, password: unknown) {
    const actor = await this.findById(actorId);
    if (actor.status !== 1 || !actor.roles?.some((role) => role.code === 'admin')) {
      throw new ForbiddenException('仅超级管理员可以修改用户密码');
    }
    if (
      typeof password !== 'string' ||
      password.length < 6 ||
      password.length > 64 ||
      !password.trim()
    ) {
      throw new BadRequestException('密码须为 6–64 位，不能全部为空格');
    }
    const user = await this.findById(id);
    if (!user.username) {
      throw new BadRequestException('微信登录用户没有账号密码，无需修改');
    }
    const result = await this.userRepo.update(id, { password: hashPassword(password) });
    if (!result.affected) throw new NotFoundException('用户不存在');
    return { success: true };
  }

  /** 后台创建账号或普通用户自助注册（账号密码登录用）。isAdmin=true 仅后台管理员接口允许挂 admin 角色 */
  async createAccount(data: {
    username: string;
    password: string;
    nickname?: string;
    isAdmin?: boolean;
    openidPrefix?: string;
  }): Promise<User> {
    const username = data.username?.trim();
    if (!username || !data.password) {
      throw new BadRequestException('账号和密码不能为空');
    }
    const exists = await this.userRepo.findOne({ where: { username } });
    if (exists) throw new BadRequestException('账号已存在');

    let roles: Role[] = [];
    if (data.isAdmin) {
      const adminRole = await this.roleRepo.findOne({
        where: { code: 'admin' },
      });
      if (adminRole) roles = [adminRole];
    }

    const prefix = data.openidPrefix || (data.isAdmin ? 'admin' : 'user');
    const user = this.userRepo.create({
      openid: `${prefix}_${username}`,
      username,
      nickname: data.nickname?.trim() || username,
      password: hashPassword(data.password),
      status: 1,
      roles,
    });
    const saved = await this.userRepo.save(user);
    return this.findById(saved.id);
  }
}
